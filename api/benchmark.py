"""
Benchmarking engine for the Biopharma LLM Research experiment.

Measures per model per question:
  - ROUGE-L F1      : token overlap between generated SQL and reference SQL
  - Factual Consistency : Jaccard similarity between result row sets
  - SQL Compliance  : generated SQL passes module table validation
  - TPS             : tokens per second (from Ollama eval metadata)
  - TTFT (ms)       : time to first token (from Ollama prompt_eval_duration)
  - Hallucinated    : SQL generated but failed validation (hallucination proxy)

Results are saved to research/benchmark_results.json after every run.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from rouge_score import rouge_scorer

load_dotenv()

_OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
_RESULTS_PATH = Path(__file__).parent.parent / "research" / "benchmark_results.json"
_QUESTIONS_PATH = Path(__file__).parent.parent / "research" / "benchmark_questions.json"
_SCHEMA_PATH = Path(__file__).parent.parent / "schema.md"

# Models to benchmark — qwen2.5-coder:7b is the primary; others pulled if available
BENCHMARK_MODELS = {
    "qwen2.5-coder:7b": "Qwen 2.5 Coder 7B",
    "llama3.1:8b": "Llama 3.1 8B",
    "mistral:latest": "Mistral 7B",
    "meditron:7b": "Meditron 7B",
}

_SCORER = rouge_scorer.RougeScorer(["rougeL"], use_stemmer=False)

# ── Module-scoped allowed tables (mirrors database.py) ───────────────
MODULE_TABLES: dict[str, set[str]] = {
    "batch": {"pharmabatches", "batchprocesssteps"},
    "mes":   {"mesproductionorders", "mesequipmentlogs", "mesdowntimeevents"},
    "cip":   {"cipcycles", "cipstepdetails"},
}

_SYSTEM_PROMPT_TMPL = """You are a pharmaceutical data analyst. Generate a T-SQL SELECT query for MS SQL Server.
OUTPUT FORMAT: Output ONLY the raw SQL SELECT statement. No markdown. No explanation. No preamble.
SQL RULES: T-SQL syntax only. Use TOP 500. Use dbo. schema prefix on all tables.
DATABASE: PharmaBatchDB on localhost\\SQLEXPRESS (read-only).
{table_list}
SCHEMA:
{schema}"""

_SCHEMA = _SCHEMA_PATH.read_text(encoding="utf-8") if _SCHEMA_PATH.exists() else ""


def _get_table_list(module: str) -> str:
    tables = {
        "batch": ["dbo.PharmaBatches", "dbo.BatchProcessSteps"],
        "mes":   ["dbo.MESProductionOrders", "dbo.MESEquipmentLogs", "dbo.MESDowntimeEvents"],
        "cip":   ["dbo.CIPCycles", "dbo.CIPStepDetails"],
    }
    return "AVAILABLE TABLES: " + ", ".join(tables.get(module, []))


def _call_ollama_benchmark(
    model: str,
    system: str,
    user: str,
    timeout: float = 120.0,
) -> tuple[str, dict]:
    """Call Ollama and return (content, metrics). metrics = {tps, ttft_ms, token_count}."""
    ollama_timeout = httpx.Timeout(connect=10.0, read=None, write=30.0, pool=5.0)
    try:
        resp = httpx.post(
            f"{_OLLAMA_URL}/api/chat",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "stream": False,
                "options": {"temperature": 0.1},  # low temp for deterministic SQL
            },
            timeout=ollama_timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data.get("message", {}).get("content", "").strip()

        eval_count = data.get("eval_count", 0)
        eval_duration_ns = data.get("eval_duration", 0)
        prompt_eval_duration_ns = data.get("prompt_eval_duration", 0)
        prompt_eval_count = data.get("prompt_eval_count", 0)

        tps = round(eval_count / (eval_duration_ns / 1e9), 2) if eval_duration_ns > 0 else 0.0
        ttft_ms = round(prompt_eval_duration_ns / 1e6, 1) if prompt_eval_duration_ns > 0 else 0.0

        return content, {
            "tps": tps,
            "ttft_ms": ttft_ms,
            "token_count": eval_count,
            "prompt_tokens": prompt_eval_count,
        }
    except Exception as e:
        return "", {"tps": 0.0, "ttft_ms": 0.0, "token_count": 0, "prompt_tokens": 0, "error": str(e)}


def _extract_sql(raw: str) -> str | None:
    """Extract SELECT statement from raw LLM output."""
    import re
    text = raw.strip()
    # Strip markdown code fences
    text = re.sub(r"```(?:sql)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"```", "", text).strip()
    if text.upper().startswith("SELECT"):
        return text.split(";")[0].strip()
    match = re.search(r"(SELECT\s+.+)", text, re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(1).split(";")[0].strip()
    return None


def _validate_sql(sql: str, module: str) -> tuple[bool, str]:
    """Returns (is_valid, reason). Mirrors database.py validation."""
    import sqlglot
    blocked = [
        "INSERT", "UPDATE", "DELETE", "DROP", "CREATE", "ALTER",
        "EXEC", "EXECUTE", "TRUNCATE", "MERGE", "GRANT", "REVOKE",
    ]
    upper = sql.upper()
    for kw in blocked:
        if kw in upper:
            return False, f"blocked keyword: {kw}"
    if not upper.lstrip().startswith("SELECT"):
        return False, "not a SELECT"
    try:
        stmts = sqlglot.parse(sql, dialect="tsql")
        if not stmts or not isinstance(stmts[0], sqlglot.exp.Select):
            return False, "not a valid SELECT after parsing"
        allowed = MODULE_TABLES.get(module, set())
        for tbl in stmts[0].find_all(sqlglot.exp.Table):
            name = tbl.name.lower()
            if name and name not in allowed:
                return False, f"table {tbl.name!r} not allowed in module {module!r}"
    except Exception as e:
        return False, f"parse error: {e}"
    return True, ""


def _execute_sql(sql: str) -> tuple[list[dict], str | None]:
    """Execute SQL via the existing database module. Returns (rows, error)."""
    try:
        from api.database import execute_dashboard_query
        rows, err = execute_dashboard_query(sql)
        return rows or [], err
    except Exception as e:
        return [], str(e)


def _rouge_l(generated: str, reference: str) -> float:
    """Compute ROUGE-L F1 between two SQL strings."""
    if not generated or not reference:
        return 0.0
    scores = _SCORER.score(reference, generated)
    return round(scores["rougeL"].fmeasure, 4)


def _factual_consistency(gen_rows: list[dict], ref_rows: list[dict]) -> float:
    """Jaccard similarity between result sets (based on stringified row values)."""
    if not gen_rows and not ref_rows:
        return 1.0
    if not gen_rows or not ref_rows:
        return 0.0

    def row_sig(row: dict) -> str:
        return "|".join(str(v) for v in row.values())

    gen_set = set(row_sig(r) for r in gen_rows)
    ref_set = set(row_sig(r) for r in ref_rows)
    intersection = len(gen_set & ref_set)
    union = len(gen_set | ref_set)
    return round(intersection / union, 4) if union > 0 else 0.0


def _model_available(model: str) -> bool:
    """Check if a model is available in Ollama."""
    try:
        resp = httpx.get(f"{_OLLAMA_URL}/api/tags", timeout=5.0)
        models = [m["name"] for m in resp.json().get("models", [])]
        return model in models
    except Exception:
        return False


def run_benchmark(
    models: list[str] | None = None,
    question_ids: list[str] | None = None,
    progress_callback=None,
) -> dict:
    """
    Run the full benchmark. Returns the results dict.

    Args:
        models: list of Ollama model names to test. Defaults to all BENCHMARK_MODELS.
        question_ids: list of question IDs to run. Defaults to all questions.
        progress_callback: optional callable(current, total, message) for progress reporting.
    """
    questions: list[dict] = json.loads(_QUESTIONS_PATH.read_text(encoding="utf-8"))
    if question_ids:
        questions = [q for q in questions if q["id"] in question_ids]

    models_to_run = models or list(BENCHMARK_MODELS.keys())
    # Filter to only available models
    available = [m for m in models_to_run if _model_available(m)]
    if not available:
        return {"error": "No models available in Ollama", "available_models": models_to_run}

    total_steps = len(available) * len(questions)
    step = 0
    run_ts = datetime.now(timezone.utc).isoformat()

    results: dict[str, Any] = {
        "run_ts": run_ts,
        "models": {},
        "summary": {},
    }

    for model in available:
        model_label = BENCHMARK_MODELS.get(model, model)
        model_results = []

        # Pre-compute reference SQL results once per question
        ref_results_cache: dict[str, list[dict]] = {}

        for q in questions:
            step += 1
            if progress_callback:
                progress_callback(step, total_steps, f"{model_label} > {q['id']}")

            qid = q["id"]
            module = q["module"]
            question = q["question"]
            ref_sql = q["reference_sql"]

            # Get reference results (cached)
            if qid not in ref_results_cache:
                ref_rows, ref_err = _execute_sql(ref_sql)
                ref_results_cache[qid] = ref_rows if not ref_err else []

            system = _SYSTEM_PROMPT_TMPL.format(
                table_list=_get_table_list(module),
                schema=_SCHEMA,
            )

            # Call model
            raw, ollama_metrics = _call_ollama_benchmark(model, system, question)

            # Extract SQL
            gen_sql = _extract_sql(raw) if raw else None
            sql_extracted = gen_sql is not None

            # Validate SQL
            sql_valid = False
            sql_valid_reason = "no SQL extracted"
            if gen_sql:
                sql_valid, sql_valid_reason = _validate_sql(gen_sql, module)

            # Execute if valid
            gen_rows: list[dict] = []
            exec_error: str | None = None
            if sql_valid and gen_sql:
                gen_rows, exec_error = _execute_sql(gen_sql)

            # Metrics
            rouge_l = _rouge_l(gen_sql or "", ref_sql)
            fc = _factual_consistency(gen_rows, ref_results_cache[qid])
            hallucinated = sql_extracted and not sql_valid  # generated SQL but it's wrong

            model_results.append({
                "id": qid,
                "module": module,
                "difficulty": q["difficulty"],
                "category": q["category"],
                "question": question,
                "generated_sql": gen_sql,
                "reference_sql": ref_sql,
                "sql_extracted": sql_extracted,
                "sql_valid": sql_valid,
                "sql_valid_reason": sql_valid_reason if not sql_valid else None,
                "exec_error": exec_error,
                "gen_row_count": len(gen_rows),
                "ref_row_count": len(ref_results_cache[qid]),
                "rouge_l": rouge_l,
                "factual_consistency": fc,
                "hallucinated": hallucinated,
                "tps": ollama_metrics["tps"],
                "ttft_ms": ollama_metrics["ttft_ms"],
                "token_count": ollama_metrics["token_count"],
            })

        # Aggregate model summary
        n = len(model_results)
        valid_results = [r for r in model_results if r["sql_extracted"]]
        n_valid = len(valid_results)

        results["models"][model] = {
            "label": model_label,
            "questions": model_results,
            "summary": {
                "total_questions": n,
                "sql_extracted_count": n_valid,
                "sql_valid_count": sum(1 for r in model_results if r["sql_valid"]),
                "hallucination_count": sum(1 for r in model_results if r["hallucinated"]),
                "json_compliance_pct": round(sum(1 for r in model_results if r["sql_valid"]) * 100.0 / n, 2) if n > 0 else 0.0,
                "hallucination_rate_pct": round(sum(1 for r in model_results if r["hallucinated"]) * 100.0 / max(n_valid, 1), 2),
                "avg_rouge_l": round(sum(r["rouge_l"] for r in model_results) / n, 4) if n > 0 else 0.0,
                "avg_factual_consistency": round(sum(r["factual_consistency"] for r in model_results) / n, 4) if n > 0 else 0.0,
                "avg_tps": round(sum(r["tps"] for r in model_results if r["tps"] > 0) / max(sum(1 for r in model_results if r["tps"] > 0), 1), 2),
                "avg_ttft_ms": round(sum(r["ttft_ms"] for r in model_results if r["ttft_ms"] > 0) / max(sum(1 for r in model_results if r["ttft_ms"] > 0), 1), 1),
                "by_module": _aggregate_by_field(model_results, "module"),
                "by_difficulty": _aggregate_by_field(model_results, "difficulty"),
            },
        }

    # Cross-model summary table
    results["summary"] = {
        model: results["models"][model]["summary"]
        for model in available
        if model in results["models"]
    }

    # Save results
    _RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing = []
    if _RESULTS_PATH.exists():
        try:
            existing = json.loads(_RESULTS_PATH.read_text(encoding="utf-8"))
            if not isinstance(existing, list):
                existing = [existing]
        except Exception:
            existing = []
    existing.append(results)
    _RESULTS_PATH.write_text(json.dumps(existing, indent=2, default=str), encoding="utf-8")

    return results


def _aggregate_by_field(results: list[dict], field: str) -> dict:
    """Aggregate ROUGE-L and compliance by a grouping field."""
    groups: dict[str, list] = {}
    for r in results:
        key = r.get(field, "unknown")
        groups.setdefault(key, []).append(r)
    out = {}
    for key, items in groups.items():
        n = len(items)
        out[key] = {
            "count": n,
            "avg_rouge_l": round(sum(i["rouge_l"] for i in items) / n, 4),
            "avg_factual_consistency": round(sum(i["factual_consistency"] for i in items) / n, 4),
            "sql_valid_pct": round(sum(1 for i in items if i["sql_valid"]) * 100.0 / n, 2),
            "hallucination_rate_pct": round(sum(1 for i in items if i["hallucinated"]) * 100.0 / max(sum(1 for i in items if i["sql_extracted"]), 1), 2),
        }
    return out


def get_latest_results() -> dict | None:
    """Load the most recent benchmark run from disk."""
    if not _RESULTS_PATH.exists():
        return None
    try:
        data = json.loads(_RESULTS_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list) and data:
            return data[-1]
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def get_all_runs() -> list[dict]:
    """Load all benchmark runs from disk."""
    if not _RESULTS_PATH.exists():
        return []
    try:
        data = json.loads(_RESULTS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else [data]
    except Exception:
        return []


def list_available_models() -> list[dict]:
    """Return list of models available in Ollama with their benchmark status."""
    try:
        resp = httpx.get(f"{_OLLAMA_URL}/api/tags", timeout=5.0)
        installed = {m["name"] for m in resp.json().get("models", [])}
    except Exception:
        installed = set()

    return [
        {
            "model_id": mid,
            "label": label,
            "installed": mid in installed,
            "is_primary": mid == "qwen2.5-coder:7b",
        }
        for mid, label in BENCHMARK_MODELS.items()
    ]
