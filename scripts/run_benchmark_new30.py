"""
Benchmark runner for new 30 questions (B11-B20, M11-M20, C11-C20).

Reuses logic from api/benchmark.py — runs all 4 models against the 30 new questions
and saves results to research/benchmark_results_new30.json.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pyodbc
from dotenv import load_dotenv
from rouge_score import rouge_scorer

load_dotenv()

# ── Paths ────────────────────────────────────────────────────────────────────
BASE = Path(__file__).parent
QUESTIONS_PATH = BASE / "research" / "benchmark_questions.json"
RESULTS_PATH   = BASE / "research" / "benchmark_results_new30.json"
SCHEMA_PATH    = BASE / "schema.md"

# ── Config ───────────────────────────────────────────────────────────────────
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
DB_SERVER  = os.getenv("DB_SERVER", r"localhost\SQLEXPRESS")
DB_NAME    = os.getenv("DB_NAME", "PharmaBatchDB")
DB_USER    = os.getenv("DB_USER", "ai_readonly")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
MAX_ROWS   = 500

BENCHMARK_MODELS = {
    "qwen2.5-coder:7b": "Qwen 2.5 Coder 7B",
    "llama3.1:8b":      "Llama 3.1 8B",
    "mistral:latest":   "Mistral 7B",
    "meditron:7b":      "Meditron 7B",
}

NEW_QUESTION_IDS = {f"B{i}" for i in range(11, 21)} | {f"M{i}" for i in range(11, 21)} | {f"C{i}" for i in range(11, 21)}

MODULE_TABLES: dict[str, set[str]] = {
    "batch": {"pharmabatches", "batchprocesssteps"},
    "mes":   {"mesproductionorders", "mesequipmentlogs", "mesdowntimeevents"},
    "cip":   {"cipcycles", "cipstepdetails"},
}

_SCHEMA = SCHEMA_PATH.read_text(encoding="utf-8") if SCHEMA_PATH.exists() else ""
_SCORER = rouge_scorer.RougeScorer(["rougeL"], use_stemmer=False)

_SYSTEM_PROMPT_TMPL = """You are a pharmaceutical data analyst. Generate a T-SQL SELECT query for MS SQL Server.
OUTPUT FORMAT: Output ONLY the raw SQL SELECT statement. No markdown. No explanation. No preamble.
SQL RULES: T-SQL syntax only. Use TOP 500. Use dbo. schema prefix on all tables.
DATABASE: PharmaBatchDB on localhost\\SQLEXPRESS (read-only).
{table_list}
SCHEMA:
{schema}"""


def _get_table_list(module: str) -> str:
    tables = {
        "batch": ["dbo.PharmaBatches", "dbo.BatchProcessSteps"],
        "mes":   ["dbo.MESProductionOrders", "dbo.MESEquipmentLogs", "dbo.MESDowntimeEvents"],
        "cip":   ["dbo.CIPCycles", "dbo.CIPStepDetails"],
    }
    return "AVAILABLE TABLES: " + ", ".join(tables.get(module, []))


def _get_connection():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={DB_SERVER};DATABASE={DB_NAME};"
        f"UID={DB_USER};PWD={DB_PASSWORD};"
        "Connection Timeout=30;"
    )
    return pyodbc.connect(conn_str, timeout=30)


def _execute_sql(sql: str) -> tuple[list[dict], str | None]:
    try:
        conn = _get_connection()
        cursor = conn.cursor()
        cursor.execute(sql)
        columns = [col[0] for col in cursor.description] if cursor.description else []
        rows = []
        for row in cursor.fetchmany(MAX_ROWS):
            rows.append(dict(zip(columns, [str(v) if v is not None else None for v in row])))
        cursor.close()
        conn.close()
        return rows, None
    except Exception as e:
        return [], str(e)


def _call_ollama(model: str, system: str, user: str, timeout: float = 180.0) -> tuple[str, dict]:
    ollama_timeout = httpx.Timeout(connect=15.0, read=None, write=30.0, pool=5.0)
    try:
        resp = httpx.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "stream": False,
                "options": {"temperature": 0.1},
            },
            timeout=ollama_timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data.get("message", {}).get("content", "").strip()

        eval_count            = data.get("eval_count", 0)
        eval_duration_ns      = data.get("eval_duration", 0)
        prompt_eval_duration_ns = data.get("prompt_eval_duration", 0)
        prompt_eval_count     = data.get("prompt_eval_count", 0)

        tps     = round(eval_count / (eval_duration_ns / 1e9), 2) if eval_duration_ns > 0 else 0.0
        ttft_ms = round(prompt_eval_duration_ns / 1e6, 1) if prompt_eval_duration_ns > 0 else 0.0

        return content, {"tps": tps, "ttft_ms": ttft_ms, "token_count": eval_count, "prompt_tokens": prompt_eval_count}
    except Exception as e:
        return "", {"tps": 0.0, "ttft_ms": 0.0, "token_count": 0, "prompt_tokens": 0, "error": str(e)}


def _extract_sql(raw: str) -> str | None:
    text = raw.strip()
    text = re.sub(r"```(?:sql)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"```", "", text).strip()
    if text.upper().startswith("SELECT"):
        return text.split(";")[0].strip()
    match = re.search(r"(SELECT\s+.+)", text, re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(1).split(";")[0].strip()
    return None


def _validate_sql(sql: str, module: str) -> tuple[bool, str]:
    import sqlglot
    blocked = ["INSERT", "UPDATE", "DELETE", "DROP", "CREATE", "ALTER",
               "EXEC", "EXECUTE", "TRUNCATE", "MERGE", "GRANT", "REVOKE"]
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


def _rouge_l(generated: str, reference: str) -> float:
    if not generated or not reference:
        return 0.0
    scores = _SCORER.score(reference, generated)
    return round(scores["rougeL"].fmeasure, 4)


def _factual_consistency(gen_rows: list[dict], ref_rows: list[dict]) -> float:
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


def _aggregate_by_field(results: list[dict], field: str) -> dict:
    groups: dict[str, list] = {}
    for r in results:
        key = r.get(field, "unknown")
        groups.setdefault(key, []).append(r)
    out = {}
    for key, items in groups.items():
        n = len(items)
        n_extracted = max(sum(1 for i in items if i["sql_extracted"]), 1)
        out[key] = {
            "count": n,
            "avg_rouge_l": round(sum(i["rouge_l"] for i in items) / n, 4),
            "avg_factual_consistency": round(sum(i["factual_consistency"] for i in items) / n, 4),
            "sql_valid_pct": round(sum(1 for i in items if i["sql_valid"]) * 100.0 / n, 2),
            "hallucination_rate_pct": round(sum(1 for i in items if i["hallucinated"]) * 100.0 / n_extracted, 2),
        }
    return out


def _model_available(model: str) -> bool:
    try:
        resp = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=5.0)
        models = [m["name"] for m in resp.json().get("models", [])]
        return model in models
    except Exception:
        return False


def main():
    print(f"[{datetime.now().isoformat()}] Loading questions...")
    all_questions: list[dict] = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    questions = [q for q in all_questions if q["id"] in NEW_QUESTION_IDS]
    # Sort by module then ID for consistent ordering
    questions.sort(key=lambda q: (q["module"], q["id"]))
    print(f"  Found {len(questions)} new questions to run.")
    assert len(questions) == 30, f"Expected 30 new questions, got {len(questions)}"

    # Check models
    available_models = [m for m in BENCHMARK_MODELS if _model_available(m)]
    print(f"  Available models: {available_models}")
    if not available_models:
        print("ERROR: No models available in Ollama. Exiting.")
        sys.exit(1)

    # Pre-compute reference SQL results
    print(f"[{datetime.now().isoformat()}] Pre-computing reference SQL results...")
    ref_results_cache: dict[str, list[dict]] = {}
    for q in questions:
        qid = q["id"]
        ref_rows, ref_err = _execute_sql(q["reference_sql"])
        if ref_err:
            print(f"  WARNING: ref SQL error for {qid}: {ref_err}")
            ref_results_cache[qid] = []
        else:
            ref_results_cache[qid] = ref_rows
            print(f"  {qid}: {len(ref_rows)} ref rows")

    run_ts = datetime.now(timezone.utc).isoformat()
    results: dict = {
        "run_ts": run_ts,
        "question_set": "new30",
        "question_ids": sorted(NEW_QUESTION_IDS),
        "models": {},
        "summary": {},
    }

    total_steps = len(available_models) * len(questions)
    step = 0

    for model in available_models:
        model_label = BENCHMARK_MODELS.get(model, model)
        print(f"\n{'='*60}")
        print(f"[{datetime.now().isoformat()}] Model: {model_label}")
        print(f"{'='*60}")
        model_results = []

        for q in questions:
            step += 1
            qid = q["id"]
            module = q["module"]
            question = q["question"]
            ref_sql = q["reference_sql"]

            print(f"  [{step}/{total_steps}] {qid} ({module}, {q['difficulty']}) ... ", end="", flush=True)

            system = _SYSTEM_PROMPT_TMPL.format(
                table_list=_get_table_list(module),
                schema=_SCHEMA,
            )

            t0 = time.time()
            raw, ollama_metrics = _call_ollama(model, system, question)
            elapsed = time.time() - t0

            if "error" in ollama_metrics:
                print(f"OLLAMA ERROR: {ollama_metrics['error']}")

            gen_sql = _extract_sql(raw) if raw else None
            sql_extracted = gen_sql is not None

            sql_valid = False
            sql_valid_reason = "no SQL extracted"
            if gen_sql:
                sql_valid, sql_valid_reason = _validate_sql(gen_sql, module)

            gen_rows: list[dict] = []
            exec_error: str | None = None
            if sql_valid and gen_sql:
                gen_rows, exec_error = _execute_sql(gen_sql)

            rouge_l = _rouge_l(gen_sql or "", ref_sql)
            fc = _factual_consistency(gen_rows, ref_results_cache[qid])
            hallucinated = sql_extracted and not sql_valid

            status = "OK" if sql_valid else ("HALLUCINATES" if hallucinated else "NO_SQL")
            print(f"{status} | ROUGE-L={rouge_l:.3f} | FC={fc:.3f} | TPS={ollama_metrics['tps']:.1f} | {elapsed:.1f}s")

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

        n = len(model_results)
        n_valid = max(sum(1 for r in model_results if r["sql_extracted"]), 1)
        sql_valid_count = sum(1 for r in model_results if r["sql_valid"])
        hallucination_count = sum(1 for r in model_results if r["hallucinated"])

        summary = {
            "total_questions": n,
            "sql_extracted_count": sum(1 for r in model_results if r["sql_extracted"]),
            "sql_valid_count": sql_valid_count,
            "hallucination_count": hallucination_count,
            "json_compliance_pct": round(sql_valid_count * 100.0 / n, 2) if n > 0 else 0.0,
            "hallucination_rate_pct": round(hallucination_count * 100.0 / n_valid, 2),
            "avg_rouge_l": round(sum(r["rouge_l"] for r in model_results) / n, 4) if n > 0 else 0.0,
            "avg_factual_consistency": round(sum(r["factual_consistency"] for r in model_results) / n, 4) if n > 0 else 0.0,
            "avg_tps": round(sum(r["tps"] for r in model_results if r["tps"] > 0) / max(sum(1 for r in model_results if r["tps"] > 0), 1), 2),
            "avg_ttft_ms": round(sum(r["ttft_ms"] for r in model_results if r["ttft_ms"] > 0) / max(sum(1 for r in model_results if r["ttft_ms"] > 0), 1), 1),
            "by_module": _aggregate_by_field(model_results, "module"),
            "by_difficulty": _aggregate_by_field(model_results, "difficulty"),
        }

        results["models"][model] = {
            "label": model_label,
            "questions": model_results,
            "summary": summary,
        }

        print(f"\n  SUMMARY for {model_label}:")
        print(f"    SQL Valid: {sql_valid_count}/{n} ({summary['json_compliance_pct']}%)")
        print(f"    Hallucination Rate: {summary['hallucination_rate_pct']}%")
        print(f"    Avg ROUGE-L: {summary['avg_rouge_l']}")
        print(f"    Avg FC: {summary['avg_factual_consistency']}")
        print(f"    Avg TPS: {summary['avg_tps']}")
        print(f"    Avg TTFT: {summary['avg_ttft_ms']} ms")

        # Save checkpoint after each model
        RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        RESULTS_PATH.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
        print(f"  [Checkpoint saved to {RESULTS_PATH}]")

    results["summary"] = {
        model: results["models"][model]["summary"]
        for model in available_models
        if model in results["models"]
    }

    RESULTS_PATH.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    print(f"\n[{datetime.now().isoformat()}] DONE. Results saved to {RESULTS_PATH}")
    print(f"Total questions run: {len(available_models) * len(questions)}")


if __name__ == "__main__":
    main()
