"""Run Meditron 7B with a truncated schema prompt (under 1000 tokens) to test
the context-window hypothesis. Appends results to benchmark_results.json."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from api.benchmark import (
    _call_ollama_benchmark, _extract_sql, _validate_sql,
    _execute_sql, _rouge_l, _factual_consistency, _RESULTS_PATH,
    _QUESTIONS_PATH, MODULE_TABLES
)
import json
from datetime import datetime, timezone
from pathlib import Path

# Truncated schema — primary keys, FKs, and column names only (~600 tokens)
_TRUNCATED_SCHEMA = """
PharmaBatches(BatchID PK, ProductCode, BatchNumber, StartDate, EndDate, Status, Yield, OperatorID)
BatchProcessSteps(StepID PK, BatchID FK, StepName, StepOrder, StartTime, EndTime, Temperature, Pressure, Status)
MESProductionOrders(OrderID PK, BatchID FK, ProductCode, PlannedQty, ActualQty, StartDate, EndDate, Status)
MESEquipmentLogs(LogID PK, OrderID FK, EquipmentID, State, StartTime, EndTime, OperatorID)
MESDowntimeEvents(EventID PK, LogID FK, EquipmentID, Cause, StartTime, EndTime, DurationMinutes, RootCause)
CIPCycles(CycleID PK, EquipmentID, StartTime, EndTime, Status, OperatorID, ValidatedBy)
CIPStepDetails(StepID PK, CycleID FK, StepName, StepOrder, StartTime, EndTime, Temperature, FlowRate, Pressure, Status)
"""

_SYSTEM_TRUNCATED = """You are a pharmaceutical data analyst. Generate a T-SQL SELECT query for MS SQL Server.
OUTPUT FORMAT: Output ONLY the raw SQL SELECT statement. No markdown. No explanation.
SQL RULES: T-SQL syntax. Use TOP 500. Use dbo. schema prefix on all tables.
DATABASE: PharmaBatchDB on localhost\SQLEXPRESS (read-only).
{table_list}
SCHEMA (abbreviated):
""" + _TRUNCATED_SCHEMA

def _get_table_list(module):
    tables = {
        "batch": ["dbo.PharmaBatches", "dbo.BatchProcessSteps"],
        "mes":   ["dbo.MESProductionOrders", "dbo.MESEquipmentLogs", "dbo.MESDowntimeEvents"],
        "cip":   ["dbo.CIPCycles", "dbo.CIPStepDetails"],
    }
    return "AVAILABLE TABLES: " + ", ".join(tables.get(module, []))

BAR_WIDTH = 20
questions = json.loads(Path(_QUESTIONS_PATH).read_text(encoding="utf-8"))
total = len(questions)

results = []
ref_cache = {}

for i, q in enumerate(questions, 1):
    filled = int(BAR_WIDTH * i / total)
    bar = "#" * filled + "." * (BAR_WIDTH - filled)
    pct = int(100 * i / total)
    print(f"[{bar}] {pct:3d}%  Meditron 7B (truncated) > {q['id']}", flush=True)

    qid = q["id"]
    if qid not in ref_cache:
        ref_rows, _ = _execute_sql(q["reference_sql"])
        ref_cache[qid] = ref_rows or []

    system = _SYSTEM_TRUNCATED.format(table_list=_get_table_list(q["module"]))
    raw, metrics = _call_ollama_benchmark("meditron:7b", system, q["question"])
    gen_sql = _extract_sql(raw) if raw else None
    sql_valid = False
    if gen_sql:
        sql_valid, _ = _validate_sql(gen_sql, q["module"])
    gen_rows = []
    if sql_valid and gen_sql:
        gen_rows, _ = _execute_sql(gen_sql)
    rouge = _rouge_l(gen_sql or "", q["reference_sql"])
    fc = _factual_consistency(gen_rows, ref_cache[qid])
    hallucinated = gen_sql is not None and not sql_valid

    results.append({
        "id": qid, "module": q["module"], "difficulty": q["difficulty"],
        "sql_extracted": gen_sql is not None, "sql_valid": sql_valid,
        "hallucinated": hallucinated, "rouge_l": rouge,
        "factual_consistency": fc, "gen_row_count": len(gen_rows),
        "tps": metrics["tps"], "ttft_ms": metrics["ttft_ms"],
    })

n = len(results)
n_extracted = sum(1 for r in results if r["sql_extracted"])
summary = {
    "total_questions": n,
    "sql_extracted_count": n_extracted,
    "sql_valid_count": sum(1 for r in results if r["sql_valid"]),
    "hallucination_count": sum(1 for r in results if r["hallucinated"]),
    "json_compliance_pct": round(sum(1 for r in results if r["sql_valid"]) * 100.0 / n, 2),
    "hallucination_rate_pct": round(sum(1 for r in results if r["hallucinated"]) * 100.0 / max(n_extracted, 1), 2),
    "avg_rouge_l": round(sum(r["rouge_l"] for r in results) / n, 4),
    "avg_factual_consistency": round(sum(r["factual_consistency"] for r in results) / n, 4),
    "avg_tps": round(sum(r["tps"] for r in results if r["tps"] > 0) / max(sum(1 for r in results if r["tps"] > 0), 1), 2),
    "avg_ttft_ms": round(sum(r["ttft_ms"] for r in results if r["ttft_ms"] > 0) / max(sum(1 for r in results if r["ttft_ms"] > 0), 1), 1),
}

run = {
    "run_ts": datetime.now(timezone.utc).isoformat(),
    "experiment": "meditron_truncated_schema",
    "models": {"meditron:7b_truncated": {"label": "Meditron 7B (truncated schema)", "questions": results, "summary": summary}},
    "summary": {"meditron:7b_truncated": summary},
}

existing = []
if _RESULTS_PATH.exists():
    try:
        existing = json.loads(_RESULTS_PATH.read_text(encoding="utf-8"))
        if not isinstance(existing, list): existing = [existing]
    except: pass
existing.append(run)
_RESULTS_PATH.write_text(json.dumps(existing, indent=2, default=str), encoding="utf-8")

print(f"\nMEDITRON TRUNCATED EXPERIMENT COMPLETE", flush=True)
print(f"SQL Compliance: {summary['json_compliance_pct']}%", flush=True)
print(f"Hallucination Rate: {summary['hallucination_rate_pct']}%", flush=True)
print(f"ROUGE-L: {summary['avg_rouge_l']}", flush=True)
print(f"SQL extracted: {n_extracted}/{n}", flush=True)
