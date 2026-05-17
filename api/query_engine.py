import re
import time
import logging
from api.database import execute_safe_query, check_engine_access
from api.llm_client import process_message, analyze_results
from api.external_llm import process_message_external, analyze_results_external
from api.chart_helper import parse_chart_recommendation
from api.audit_log import log_query
from api.models import ChatResponse, ChartData

logger = logging.getLogger(__name__)


def handle_chat(
    message: str,
    username: str,
    history: list[dict] | None = None,
    engine: str = "local",
    module: str = "batch",
) -> ChatResponse:
    """
    Full pipeline: message → LLM → SQL → execute → analyse → chart.

    Engine routing:
      - "local"   → Ollama (full access: batch, mes, cip)
      - "chatgpt" → OpenAI GPT (CIP only)
      - "groq"    → Groq Llama (CIP only)

    Module routing:
      - "batch" → PharmaBatches + BatchProcessSteps
      - "mes"   → MESProductionOrders + MESEquipmentLogs + MESDowntimeEvents
      - "cip"   → CIPCycles + CIPStepDetails
    """
    start = time.monotonic()
    is_external = engine in ("chatgpt", "groq")

    # ── Step 0: Access control ──────────────────────────────────────
    ok, deny_msg = check_engine_access(engine, module)
    if not ok:
        return ChatResponse(error=deny_msg)

    # ── Step 1: LLM processes the message ───────────────────────────
    try:
        if is_external:
            sql, chat_text = process_message_external(engine, message, history or [], module)
        else:
            sql, chat_text = process_message(message, history or [], module)
    except Exception as e:
        _safe_log(username, message, "", 0, _ms(start), str(e), engine, module)
        return ChatResponse(
            error=f"The AI model ({engine}) is currently unavailable. {str(e)}"
        )

    # ── Step 2: Conversational reply ────────────────────────────────
    if chat_text is not None:
        _safe_log(username, message, "", 0, _ms(start), engine=engine, module=module)
        return ChatResponse(explanation=chat_text)

    # ── Step 3: Execute validated SQL (module-scoped) ───────────────
    results, db_error = execute_safe_query(sql, module)

    if db_error:
        _safe_log(username, message, sql, 0, _ms(start), db_error, engine, module)
        return ChatResponse(sql=sql, error=db_error)

    row_count = len(results)

    # ── Step 4: Analyse + chart recommendation ──────────────────────
    explanation = f"Query returned {row_count} row(s)."
    chart: ChartData | None = None

    try:
        if is_external:
            explanation, chart_rec = analyze_results_external(engine, message, sql, results)
        else:
            explanation, chart_rec = analyze_results(message, sql, results, module)
        logger.info(f"Chart recommendation ({engine}/{module}): {chart_rec!r}")
        chart = parse_chart_recommendation(chart_rec, results)
        if chart is None and chart_rec and not chart_rec.strip().upper().startswith("TABLE"):
            logger.warning(f"Chart parsing returned None for: {chart_rec!r}")
    except Exception as e:
        logger.error(f"Chart analysis failed ({engine}/{module}): {e}", exc_info=True)

    # ── Fallback: auto-chart if LLM missed it ──────────────────────
    if chart is None and results and _user_wants_chart(message):
        chart = _auto_chart(message, results)
        if chart:
            logger.info(f"Auto-chart fallback: {chart.chart_type}")

    _safe_log(username, message, sql, row_count, _ms(start), engine=engine, module=module)

    return ChatResponse(
        sql=sql,
        results=results,
        row_count=row_count,
        chart=chart,
        explanation=explanation,
    )


# ── Helpers ──────────────────────────────────────────────────────────

def _ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


def _safe_log(username, question, sql, rows, ms, error=None, engine="local", module="batch"):
    try:
        log_query(username, question, sql, rows, ms, error)
    except Exception:
        pass


_CHART_KEYWORDS = re.compile(
    r"\b(chart|graph|pie|bar|line|heatmap|heat map|scatter|plot|diagram|"
    r"visuali[zs]e|visuali[zs]ation|doughnut|donut|radar|polar|trend|histogram|"
    r"treemap|funnel|gauge|waterfall|sankey|sunburst|rose|nightingale|box\s?plot)\b",
    re.IGNORECASE,
)

_CHART_TYPE_MAP = {
    "pie": "pie", "donut": "doughnut", "doughnut": "doughnut",
    "bar": "bar", "histogram": "bar",
    "line": "line", "trend": "line", "area": "area",
    "heatmap": "heatmap", "heat map": "heatmap",
    "scatter": "scatter",
    "radar": "radar", "spider": "radar",
    "treemap": "treemap", "tree map": "treemap",
    "funnel": "funnel", "gauge": "gauge",
    "waterfall": "waterfall", "sankey": "sankey",
    "sunburst": "sunburst", "nightingale": "nightingale", "rose": "nightingale",
    "boxplot": "boxplot", "box plot": "boxplot",
}


def _user_wants_chart(message: str) -> bool:
    return bool(_CHART_KEYWORDS.search(message))


def _detect_chart_type(message: str) -> str:
    lower = message.lower()
    for keyword, ctype in _CHART_TYPE_MAP.items():
        if keyword in lower:
            return ctype
    return "bar"


def _auto_chart(message: str, results: list[dict]) -> ChartData | None:
    if not results or len(results) < 2:
        return None
    import json
    chart_type = _detect_chart_type(message)
    fake_rec = json.dumps({"chart_type": chart_type, "title": "Query Results"})
    return parse_chart_recommendation(fake_rec, results)
