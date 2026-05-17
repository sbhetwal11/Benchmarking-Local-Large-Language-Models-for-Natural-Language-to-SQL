import json
from datetime import datetime, timezone
from pathlib import Path

LOG_PATH = Path(__file__).parent.parent / "audit.log"


def log_query(
    username: str,
    question: str,
    sql: str,
    row_count: int,
    execution_ms: int,
    error: str | None = None,
    engine: str = "local",
    module: str = "batch",
    tps: float = 0.0,
    ttft_ms: float = 0.0,
    token_count: int = 0,
    sql_valid: bool | None = None,
) -> None:
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "user": username,
        "engine": engine,
        "module": module,
        "question": question,
        "sql": sql,
        "rows": row_count,
        "execution_ms": execution_ms,
        "error": error,
        "tps": tps,
        "ttft_ms": ttft_ms,
        "token_count": token_count,
        "sql_valid": sql_valid,
    }
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def read_log_entries(limit: int = 1000) -> list[dict]:
    """Read the last `limit` audit log entries."""
    if not LOG_PATH.exists():
        return []
    try:
        lines = LOG_PATH.read_text(encoding="utf-8").strip().splitlines()
        entries = []
        for line in lines[-limit:]:
            try:
                entries.append(json.loads(line))
            except Exception:
                pass
        return entries
    except Exception:
        return []
