import os
import re
import pyodbc
import sqlglot
from decimal import Decimal
from typing import Any
from dotenv import load_dotenv

load_dotenv()

# ── Module → allowed tables mapping ────────────────────────────────────

MODULE_TABLES = {
    "batch": {"pharmabatches", "batchprocesssteps"},
    "mes":   {"mesproductionorders", "mesequipmentlogs", "mesdowntimeevents"},
    "cip":   {"cipcycles", "cipstepdetails"},
}

# Which modules each engine can access
ENGINE_ACCESS = {
    "local":   {"batch", "mes", "cip"},        # LocalAI: everything
    "chatgpt": {"cip"},                         # ChatGPT: CIP only
    "groq":    {"cip"},                         # Groq: CIP only
}

_MAX_ROWS = int(os.getenv("MAX_ROWS", "500"))

# Simple connection pool
_pool: list[pyodbc.Connection] = []
_POOL_MAX = 5


def _conn_str() -> str:
    server = os.getenv('DB_SERVER', '')
    db = os.getenv('DB_NAME', '')
    user = os.getenv('DB_USER', '')
    pwd = os.getenv('DB_PASSWORD', '')
    return (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={server};"
        f"DATABASE={db};"
        f"UID={user};"
        f"PWD={pwd};"
    )


def get_connection() -> pyodbc.Connection:
    if _pool:
        conn = _pool.pop()
        try:
            conn.cursor().execute("SELECT 1")
            return conn
        except Exception:
            pass
    return pyodbc.connect(_conn_str(), autocommit=True)


def release_connection(conn: pyodbc.Connection) -> None:
    if len(_pool) < _POOL_MAX:
        _pool.append(conn)
    else:
        try:
            conn.close()
        except Exception:
            pass


def check_engine_access(engine: str, module: str) -> tuple[bool, str]:
    """Check if the given engine is allowed to access the given module."""
    allowed = ENGINE_ACCESS.get(engine, set())
    if module not in allowed:
        engine_label = {"local": "LocalAI", "chatgpt": "ChatGPT", "groq": "Groq"}.get(engine, engine)
        return False, f"{engine_label} does not have access to {module.upper()} data. Only LocalAI can query Batch and MES modules."
    return True, ""


def _validate_sql(sql: str, module: str) -> tuple[bool, str]:
    """Validate SQL: only SELECT, only on tables allowed for the module."""
    sql_stripped = sql.strip()

    # Block dangerous keywords
    upper = sql_stripped.upper()
    blocked = ["INSERT", "UPDATE", "DELETE", "DROP", "CREATE", "ALTER",
               "EXEC", "EXECUTE", "XP_", "SP_", "OPENROWSET", "BULK",
               "TRUNCATE", "MERGE", "GRANT", "REVOKE", "DENY"]
    for kw in blocked:
        if re.search(rf"\b{re.escape(kw)}\b", upper):
            return False, f"Blocked keyword: {kw}"

    if not upper.lstrip().startswith("SELECT"):
        return False, "Not a SELECT statement"

    try:
        statements = sqlglot.parse(sql_stripped, dialect="tsql")
    except Exception as e:
        return False, f"Parse error: {e}"

    if len(statements) != 1:
        return False, "Multiple statements not allowed"

    stmt = statements[0]
    if stmt is None:
        return False, "Empty statement"

    if not isinstance(stmt, sqlglot.exp.Select):
        return False, "Only SELECT statements allowed"

    # Extract all table references
    allowed_tables = MODULE_TABLES.get(module, set())
    tables = [t.name.lower() for t in stmt.find_all(sqlglot.exp.Table)]
    for tbl in tables:
        if tbl and tbl not in allowed_tables:
            allowed_str = ", ".join(sorted(allowed_tables))
            return False, f"Table '{tbl}' is not allowed in the {module.upper()} module. Allowed: {allowed_str}"

    return True, ""


def execute_safe_query(sql: str, module: str = "batch") -> tuple[list[dict[str, Any]], str | None]:
    """Validate and execute SQL for the given module."""
    ok, reason = _validate_sql(sql, module)
    if not ok:
        return [], f"SQL validation failed: {reason}"

    # Inject TOP cap
    upper = sql.strip().upper()
    if "SELECT TOP" not in upper and "SELECT DISTINCT TOP" not in upper:
        sql = re.sub(
            r"(?i)^(\s*SELECT\s+(?:DISTINCT\s+)?)",
            rf"\g<1>TOP {_MAX_ROWS} ",
            sql.strip(),
            count=1,
        )

    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(sql)
        columns = [col[0] for col in cursor.description]
        rows = []
        for row in cursor.fetchmany(_MAX_ROWS):
            rows.append({col: (val.isoformat() if hasattr(val, "isoformat")
                               else float(val) if isinstance(val, Decimal)
                               else val)
                         for col, val in zip(columns, row)})
        return rows, None
    except pyodbc.Error as e:
        return [], f"Database error: {e.args[-1] if e.args else str(e)}"
    except Exception as e:
        return [], f"Unexpected error: {str(e)}"
    finally:
        if conn:
            release_connection(conn)


def execute_dashboard_query(sql: str) -> tuple[list[dict[str, Any]], str | None]:
    """Execute a pre-built dashboard query (no LLM involvement, trusted SQL)."""
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(sql)
        columns = [col[0] for col in cursor.description]
        rows = []
        for row in cursor.fetchall():
            rows.append({col: (val.isoformat() if hasattr(val, "isoformat")
                               else float(val) if isinstance(val, Decimal)
                               else val)
                         for col, val in zip(columns, row)})
        return rows, None
    except Exception as e:
        return [], str(e)
    finally:
        if conn:
            release_connection(conn)


def check_db_health() -> bool:
    try:
        conn = get_connection()
        conn.cursor().execute("SELECT 1")
        release_connection(conn)
        return True
    except Exception:
        return False
