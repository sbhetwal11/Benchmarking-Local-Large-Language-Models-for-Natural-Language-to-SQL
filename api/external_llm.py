"""
External LLM clients — ChatGPT (OpenAI) and Groq (Llama).

ACCESS MODEL (Phase 2):
  - External engines can ONLY access CIP module tables (CIPCycles, CIPStepDetails).
  - Batch and MES data is restricted to LocalAI only.
  - No tablet filtering needed for CIP — all CIP data is accessible.
"""

import os
import re
import json
import logging
import sqlglot
from pathlib import Path
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

load_dotenv()

def _get_openai_key(): return os.getenv("OPENAI_API_KEY", "")
def _get_openai_model(): return os.getenv("OPENAI_MODEL", "gpt-4o")
def _get_groq_key(): return os.getenv("GROQ_API_KEY", "")
def _get_groq_model(): return os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# Load schema once
_SCHEMA_PATH = Path(__file__).parent.parent / "schema.md"
_SCHEMA = _SCHEMA_PATH.read_text(encoding="utf-8") if _SCHEMA_PATH.exists() else ""

# ── CIP-only system prompt for external engines ────────────────────────
_EXTERNAL_CIP_PROMPT = f"""OUTPUT FORMAT — follow this strictly:
- If you generate a SQL query, output ONLY the raw SQL. No markdown. No explanation. No preamble. Just the SELECT statement.
- If you reply conversationally, start with CHAT: then your response.
- NEVER explain how to write SQL. YOU generate the query and the system runs it.

WHEN TO GENERATE SQL vs CHAT:
- Any message about CIP, cleaning, cycles, conductivity, TOC, chemicals, rinse, sanitize, equipment cleaning → generate SQL.
- When users ask for charts or visualizations → generate the SQL that produces the data.
- Ambiguous messages that COULD be about CIP data → generate SQL.
- Pure greetings and small talk → CHAT: and respond naturally in 1 sentence.

YOU ARE: CIP Analytics AI Analyst, connected to a Clean-In-Place system database.
You can ALWAYS query it. Never say you cannot access or provide data.

DATA ACCESS: You ONLY have access to CIP (Clean-In-Place) data.
You CANNOT access Batch or MES data. If asked about those, explain only CIP data is available in this view.

AVAILABLE TABLES (CIP module only):
- dbo.CIPCycles — cleaning cycles (CycleID, CycleNumber, EquipmentID, EquipmentName, EquipmentType, RecipeName, StartTime, EndTime, TotalDurationMinutes, Result, FinalConductivity, FinalTOC, FinalpH, ConductivityLimit, TOCLimit, OperatorID, VerifiedBy, ProductBefore, ProductAfter)
- dbo.CIPStepDetails — steps within each cycle (StepID, CycleID, CycleNumber, StepSequence, StepName, ChemicalUsed, ChemicalConcentration, SetpointTemp, ActualTemp, FlowRate, SetpointFlowRate, DurationSeconds, SetpointDuration, Conductivity, Status, Recirculations)

JOIN: CIPStepDetails.CycleID = CIPCycles.CycleID

SQL RULES:
- Only SELECT on dbo.CIPCycles and dbo.CIPStepDetails. T-SQL syntax. Use TOP 500 by default.
- Use TOP (not LIMIT), GETDATE(), DATEADD/DATEDIFF for dates.
- Use aggregate functions, GROUP BY, HAVING for analysis.
- Use CASE WHEN for conditional calculations.
- For heatmaps, produce exactly 3 columns: two category columns and one numeric value.

{_SCHEMA}"""

_EXTERNAL_CHART_PROMPT = (
    "Data visualization expert. Given query results, decide the best chart type.\n"
    "Output ONLY the word TABLE or a JSON object. No explanation. No markdown.\n\n"
    '{"chart_type":"...","title":"...","label_key":"col","value_key":"col"}\n'
    'For heatmaps: {"chart_type":"heatmap","title":"...","x_key":"col","y_key":"col","value_key":"col"}\n'
    'For scatter: {"chart_type":"scatter","title":"...","x_key":"col","y_key":"col"}\n\n'
    "chart_type options: bar, horizontal_bar, stacked_bar, line, area, "
    "pie, doughnut, nightingale, heatmap, scatter, treemap, sunburst, "
    "funnel, gauge, radar, boxplot, waterfall, sankey.\n\n"
    "All keys MUST match exact column names from the result set.\n"
    "If the user explicitly asks for a specific chart type, ALWAYS use that type.\n"
    "Output ONLY the JSON or TABLE. Nothing else."
)


# ── Response parsing ────────────────────────────────────────────────────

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


def _validate_select(sql: str) -> bool:
    try:
        stmts = sqlglot.parse(sql, dialect="tsql")
        return bool(stmts) and isinstance(stmts[0], sqlglot.exp.Select)
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════════════════
#  ChatGPT (OpenAI)
# ═══════════════════════════════════════════════════════════════════════

def _call_chatgpt(messages: list[dict], temperature: float = 0.3) -> str:
    if not _get_openai_key():
        raise RuntimeError("OPENAI_API_KEY is not set in .env")
    try:
        from openai import OpenAI
        client = OpenAI(api_key=_get_openai_key())
        resp = client.chat.completions.create(
            model=_get_openai_model(),
            messages=messages,
            temperature=temperature,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        raise RuntimeError(f"ChatGPT error: {e}")


# ═══════════════════════════════════════════════════════════════════════
#  Groq (Llama 3.3 70B)
# ═══════════════════════════════════════════════════════════════════════

def _call_groq(messages: list[dict], temperature: float = 0.3) -> str:
    if not _get_groq_key():
        raise RuntimeError("GROQ_API_KEY is not set in .env")
    try:
        from groq import Groq
        client = Groq(api_key=_get_groq_key())
        resp = client.chat.completions.create(
            model=_get_groq_model(),
            messages=messages,
            temperature=temperature,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        raise RuntimeError(f"Groq error: {e}")


# ═══════════════════════════════════════════════════════════════════════
#  Unified interface
# ═══════════════════════════════════════════════════════════════════════

def _call_engine(engine: str, system: str, messages: list[dict], temperature: float = 0.3) -> str:
    full = [{"role": "system", "content": system}] + messages
    if engine == "chatgpt":
        return _call_chatgpt(full, temperature)
    elif engine == "groq":
        return _call_groq(full, temperature)
    else:
        raise ValueError(f"Unknown engine: {engine}")


def process_message_external(
    engine: str,
    user_message: str,
    history: list[dict],
    module: str = "cip",
    max_attempts: int = 2,
) -> tuple[str | None, str | None]:
    """External engines can only query CIP module."""
    messages: list[dict] = []
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_message})

    last_error = ""
    prev_raw = ""

    for attempt in range(max_attempts):
        if attempt > 0:
            messages.append({"role": "assistant", "content": prev_raw})
            messages.append({
                "role": "user",
                "content": (
                    f"{last_error} "
                    "Output ONLY a valid T-SQL SELECT on dbo.CIPCycles or dbo.CIPStepDetails. "
                    "No explanation. Just the SQL."
                ),
            })

        raw = _call_engine(engine, _EXTERNAL_CIP_PROMPT, messages)
        prev_raw = raw
        sql, chat_text = _parse_response(raw)

        if chat_text is not None:
            return None, chat_text

        if not sql or not sql.upper().startswith("SELECT"):
            last_error = "Not a SELECT statement."
            continue

        if not _validate_select(sql):
            last_error = "Not a valid SELECT after parsing."
            continue

        return sql, None

    return None, (
        "I tried to query the database but couldn't generate valid SQL. "
        "Could you rephrase your question?"
    )


def analyze_results_external(
    engine: str,
    user_message: str,
    sql: str,
    results: list[dict],
) -> tuple[str, str]:
    if not results:
        return "The query returned no results.", "TABLE"

    col_names = list(results[0].keys())
    row_count = len(results)
    sample = results[:5]
    all_data_for_analysis = results if row_count <= 100 else sample

    explanation_prompt = (
        f'The user asked: "{user_message}"\n'
        f"SQL executed: {sql}\n"
        f"Returned {row_count} rows.  Columns: {col_names}\n"
        f"Data: {all_data_for_analysis}\n\n"
        "Write a clear, direct analytical summary of what the data shows. "
        "Mention specific numbers, trends, patterns from the data. "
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
        explanation = _call_engine(
            engine,
            "You are a CIP (Clean-In-Place) process analyst. "
            "Summarize query results clearly and specifically, referencing actual values.",
            [{"role": "user", "content": explanation_prompt}],
        )
    except Exception:
        explanation = f"Query returned {row_count} row(s)."

    try:
        chart_rec = _call_engine(
            engine,
            _EXTERNAL_CHART_PROMPT,
            [{"role": "user", "content": chart_prompt}],
        )
    except Exception:
        chart_rec = "TABLE"

    return explanation, chart_rec


def check_external_health(engine: str) -> bool:
    if engine == "chatgpt":
        return bool(_get_openai_key())
    elif engine == "groq":
        return bool(_get_groq_key())
    return False
