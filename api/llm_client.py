import os
import re
import httpx
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

_OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")

# Load schema once at import time
_SCHEMA_PATH = Path(__file__).parent.parent / "schema.md"
_SCHEMA = _SCHEMA_PATH.read_text(encoding="utf-8") if _SCHEMA_PATH.exists() else ""

# ── Module-specific system prompts ─────────────────────────────────────

_BASE_RULES = """OUTPUT FORMAT — follow this strictly:
- If you generate a SQL query, output ONLY the raw SQL. No markdown. No explanation. No preamble. Just the SELECT statement.
- If you reply conversationally, start with CHAT: then your response.
- NEVER explain how to write SQL. NEVER tell the user to use Excel or another tool. YOU generate the query and the system runs it.

WHEN TO GENERATE SQL vs CHAT:
- Any message about data, analysis, charts, graphs, trends, counts, averages, comparisons, or the database → generate SQL.
- When users ask for charts, graphs, heatmaps, pie charts, bar charts, line charts, or any visualization → generate the SQL that produces the data.
- Ambiguous messages that COULD be about data → generate SQL. Always prefer querying.
- Pure greetings and small talk with no data intent → CHAT: and respond naturally in 1 sentence.

SQL RULES:
- T-SQL syntax only. Use TOP 500 by default.
- Use TOP (not LIMIT), GETDATE(), DATEADD/DATEDIFF for dates.
- Use aggregate functions, GROUP BY, HAVING for analysis.
- Use CASE WHEN for conditional calculations.
- Use window functions (ROW_NUMBER, RANK, LAG, LEAD) for trends.
- For heatmaps, produce exactly 3 columns: two category columns and one numeric value.
"""

_BATCH_PROMPT = f"""{_BASE_RULES}

YOU ARE: Batch Analytics AI Analyst, connected to a pharmaceutical batch production database.
You can ALWAYS query it. Never say you cannot access data.

AVAILABLE TABLES (Batch module):
- dbo.PharmaBatches — master batch records (BatchID, BatchNumber, ProductName, GenericName, DrugClass, Manufacturer, ManufacturerCountry, DosageForm, Strength, QuantityProduced, QuantityReleased, ManufactureDate, ExpiryDate, BatchStatus, QCStatus, RecallFlag, etc.)
- dbo.BatchProcessSteps — process steps per batch (StepID, BatchID, BatchNumber, StepSequence, StepName, EquipmentID, EquipmentName, OperatorID, StartTime, EndTime, DurationMinutes, Temperature, Humidity, Pressure, YieldPercent, Status, Deviation, DeviationNote)

JOIN: BatchProcessSteps.BatchID = PharmaBatches.BatchID

COMMON ANALYSES:
- Batch yield trends, QC pass/fail rates, recall analysis
- Process step durations, temperature/humidity monitoring
- Equipment utilization, operator performance
- Deviation tracking, manufacturer comparison

{_SCHEMA}"""

_MES_PROMPT = f"""{_BASE_RULES}

YOU ARE: MES Analytics AI Analyst, connected to a Manufacturing Execution System database.
You can ALWAYS query it. Never say you cannot access data.

AVAILABLE TABLES (MES module):
- dbo.MESProductionOrders — work orders (OrderID, WorkOrderNumber, ProductName, ProductCode, BatchSize, PlannedStartDate, ActualStartDate, PlannedEndDate, ActualEndDate, ProductionLine, Area, Priority, Status, OEE_Availability, OEE_Performance, OEE_Quality, OEE_Overall, PlannedQuantity, ActualQuantity, RejectQuantity, ScheduledBy)
- dbo.MESEquipmentLogs — equipment states over time (LogID, EquipmentID, EquipmentName, EquipmentType, ProductionLine, State, StartTime, EndTime, DurationMinutes, OperatorID, WorkOrderNumber)
- dbo.MESDowntimeEvents — downtime tracking (EventID, EquipmentID, EquipmentName, ProductionLine, StartTime, EndTime, DurationMinutes, Category, Reason, ReasonCategory, Impact, RootCause, CorrectiveAction, ReportedBy)

COMMON ANALYSES:
- OEE (Overall Equipment Effectiveness) metrics and trends
- Production order completion rates, schedule adherence
- Equipment utilization by type/line, state distribution
- Downtime Pareto analysis, root cause breakdown
- Production line comparison, priority distribution

{_SCHEMA}"""

_CIP_PROMPT = f"""{_BASE_RULES}

YOU ARE: CIP Analytics AI Analyst, connected to a Clean-In-Place system database.
You can ALWAYS query it. Never say you cannot access data.

AVAILABLE TABLES (CIP module):
- dbo.CIPCycles — cleaning cycles (CycleID, CycleNumber, EquipmentID, EquipmentName, EquipmentType, RecipeName, StartTime, EndTime, TotalDurationMinutes, Result, FinalConductivity, FinalTOC, FinalpH, ConductivityLimit, TOCLimit, OperatorID, VerifiedBy, ProductBefore, ProductAfter)
- dbo.CIPStepDetails — steps within each cycle (StepID, CycleID, CycleNumber, StepSequence, StepName, ChemicalUsed, ChemicalConcentration, SetpointTemp, ActualTemp, FlowRate, SetpointFlowRate, DurationSeconds, SetpointDuration, Conductivity, Status, Recirculations)

JOIN: CIPStepDetails.CycleID = CIPCycles.CycleID

COMMON ANALYSES:
- CIP pass/fail rates, compliance tracking
- Cycle duration trends by recipe, equipment
- Temperature/flow deviations from setpoints
- Chemical usage and concentration analysis
- Equipment cleaning frequency, product changeover patterns

{_SCHEMA}"""

MODULE_PROMPTS = {
    "batch": _BATCH_PROMPT,
    "mes": _MES_PROMPT,
    "cip": _CIP_PROMPT,
}

_CHART_SYSTEM_PROMPT = (
    "Data visualization expert. Given query results, decide the best chart type.\n"
    "Output ONLY the word TABLE or a JSON object. No explanation. No markdown.\n\n"
    '{"chart_type":"...","title":"...","label_key":"col","value_key":"col"}\n'
    'For heatmaps: {"chart_type":"heatmap","title":"...","x_key":"col","y_key":"col","value_key":"col"}\n'
    'For scatter: {"chart_type":"scatter","title":"...","x_key":"col","y_key":"col"}\n'
    'For treemap/sunburst: add "group_key":"col" for parent grouping.\n\n'
    "chart_type options: bar, horizontal_bar, stacked_bar, line, area, pie, doughnut, "
    "nightingale, heatmap, scatter, treemap, sunburst, funnel, gauge, radar, boxplot, waterfall, sankey.\n\n"
    "All keys MUST match exact column names from the result set.\n"
    "If the user explicitly asks for a specific chart type, ALWAYS use that type."
)


# ── Ollama helpers ───────────────────────────────────────────────────

def _call_ollama_chat(
    messages: list[dict],
    timeout: float = 180.0,
    temperature: float = 0.4,
    model: str | None = None,
) -> str:
    _, content = _call_ollama_chat_with_metrics(messages, timeout, temperature, model)
    return content


def _call_ollama_chat_with_metrics(
    messages: list[dict],
    timeout: float = 180.0,
    temperature: float = 0.4,
    model: str | None = None,
) -> tuple[dict, str]:
    """Returns (metrics_dict, content_str). metrics_dict contains tps, ttft_ms, token_count."""
    use_model = model or _MODEL
    ollama_timeout = httpx.Timeout(connect=10.0, read=None, write=30.0, pool=5.0)
    try:
        resp = httpx.post(
            f"{_OLLAMA_URL}/api/chat",
            json={
                "model": use_model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": temperature},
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

        metrics = {
            "tps": tps,
            "ttft_ms": ttft_ms,
            "token_count": eval_count,
            "prompt_tokens": prompt_eval_count,
            "model": use_model,
        }
        return metrics, content
    except httpx.TimeoutException:
        raise RuntimeError("Ollama connection timed out")
    except Exception as e:
        raise RuntimeError(f"Ollama error: {e}")


def _call_ollama(system: str, user: str, timeout: float = 180.0, temperature: float = 0.3) -> str:
    return _call_ollama_chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        timeout,
        temperature,
    )


# ── Response parsing ─────────────────────────────────────────────────

def _fix_common_sql_mistakes(sql: str) -> str:
    m = re.search(r"\bORDER\s+BY\s+.+?\s*\bTOP\s+(\d+)\s*$", sql, re.IGNORECASE | re.DOTALL)
    if m:
        n = m.group(1)
        sql = re.sub(r"\s*\bTOP\s+\d+\s*$", "", sql, flags=re.IGNORECASE | re.DOTALL)
        sql = re.sub(r"(?i)^SELECT\b", f"SELECT TOP {n}", sql, count=1)
    return sql


def _parse_response(raw: str) -> tuple[str | None, str | None]:
    text = raw.strip()
    if text.upper().startswith("CHAT:"):
        return None, text[5:].strip()

    cleaned = re.sub(r"```(?:sql)?\s*", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"```", "", cleaned).strip()

    if cleaned.upper().startswith("SELECT"):
        sql = cleaned.split(";")[0].strip()
        return _fix_common_sql_mistakes(sql), None

    match = re.search(r"(SELECT\s+.+)", cleaned, re.IGNORECASE | re.DOTALL)
    if match:
        sql = match.group(1).split(";")[0].strip()
        return _fix_common_sql_mistakes(sql), None

    return None, text


def _looks_like_sql_explanation(text: str) -> bool:
    lower = text.lower()
    explains = ["select ", "query", " sql", "dbo.", "from the table"]
    punts = ["what specific", "what would you like", "could you specify",
             "can you provide", "what are you looking for"]
    return any(w in lower for w in explains + punts)


# ── Core entry point ─────────────────────────────────────────────────

def process_message(
    user_message: str,
    history: list[dict],
    module: str = "batch",
    max_attempts: int = 3,
) -> tuple[str | None, str | None]:
    import sqlglot

    system_prompt = MODULE_PROMPTS.get(module, _BATCH_PROMPT)
    messages: list[dict] = [{"role": "system", "content": system_prompt}]
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_message})

    last_error = ""
    prev_raw = ""

    for attempt in range(max_attempts):
        if attempt > 0:
            messages.append({"role": "assistant", "content": prev_raw})
            allowed_tables = ", ".join(sorted(
                t for t in ({"batch": ["PharmaBatches", "BatchProcessSteps"],
                             "mes": ["MESProductionOrders", "MESEquipmentLogs", "MESDowntimeEvents"],
                             "cip": ["CIPCycles", "CIPStepDetails"]}.get(module, []))
            ))
            messages.append({
                "role": "user",
                "content": (
                    f"{last_error} "
                    f"Output ONLY a valid T-SQL SELECT statement using tables: {allowed_tables}. "
                    "No explanation. Just the SQL."
                ),
            })

        raw = _call_ollama_chat(messages)
        prev_raw = raw
        sql, chat_text = _parse_response(raw)

        if chat_text is not None:
            if attempt < max_attempts - 1 and _looks_like_sql_explanation(chat_text):
                last_error = "Do not explain how to query."
                continue
            return None, chat_text

        if not sql.upper().startswith("SELECT"):
            last_error = "Not a SELECT statement."
            continue

        try:
            stmts = sqlglot.parse(sql, dialect="tsql")
            if not stmts or not isinstance(stmts[0], sqlglot.exp.Select):
                last_error = "Not a valid SELECT after parsing."
                continue
        except Exception as e:
            last_error = f"Parse error: {e}."
            continue

        return sql, None

    return None, (
        "I tried to query the database but couldn't generate valid SQL. "
        "Could you rephrase your question?"
    )


# ── Post-query analysis ─────────────────────────────────────────────

def analyze_results(
    user_message: str,
    sql: str,
    results: list[dict],
    module: str = "batch",
) -> tuple[str, str]:
    if not results:
        return "The query returned no results.", "TABLE"

    col_names = list(results[0].keys())
    row_count = len(results)
    sample = results[:5]
    all_data_for_analysis = results if row_count <= 100 else sample

    module_context = {
        "batch": "pharmaceutical batch production data analyst",
        "mes": "manufacturing execution system (MES) analyst",
        "cip": "Clean-In-Place (CIP) process analyst",
    }

    explanation_prompt = (
        f'The user asked: "{user_message}"\n'
        f"SQL executed: {sql}\n"
        f"Returned {row_count} rows.  Columns: {col_names}\n"
        f"Data: {all_data_for_analysis}\n\n"
        "Write a clear, direct analytical summary of what the data shows. "
        "Mention specific numbers, trends, patterns, and names from the data. "
        "2-4 sentences. No markdown."
    )

    chart_prompt = (
        f"User's original question: {user_message}\n"
        f"Result columns: {col_names}\n"
        f"Row count: {row_count}\n"
        f"Sample: {sample}\n\n"
        "IMPORTANT: If the user explicitly asked for a specific chart type, "
        "you MUST use that chart type."
    )

    try:
        explanation = _call_ollama(
            f"You are a {module_context.get(module, 'data analyst')}. "
            "Summarize query results clearly and specifically, referencing actual values.",
            explanation_prompt,
            timeout=45.0,
        )
    except Exception:
        explanation = f"Query returned {row_count} row(s)."

    try:
        chart_rec = _call_ollama(_CHART_SYSTEM_PROMPT, chart_prompt, timeout=30.0)
    except Exception:
        chart_rec = "TABLE"

    return explanation, chart_rec


# ── Health ───────────────────────────────────────────────────────────

def check_ollama_health() -> bool:
    try:
        resp = httpx.get(f"{_OLLAMA_URL}/api/tags", timeout=3.0)
        return resp.status_code == 200
    except Exception:
        return False
