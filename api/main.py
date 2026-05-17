import os
import time
from pathlib import Path
from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv

from api.models import ChatRequest, ChatResponse, HealthResponse, SchemaResponse, DashboardResponse
from api.auth import get_current_user, check_keycloak_health
from api.database import check_db_health, execute_dashboard_query
from api.llm_client import check_ollama_health
from api.external_llm import check_external_health
from api.query_engine import handle_chat
from api.dashboard import get_batch_dashboard, get_mes_dashboard, get_cip_dashboard, get_filter_options
from api.survey import submit_response, get_survey_results, get_raw_responses, SURVEY_DEFINITION
from api.benchmark import get_latest_results, get_all_runs, list_available_models, run_benchmark, _QUESTIONS_PATH
from api.audit_log import read_log_entries

load_dotenv()

app = FastAPI(
    title="AI Data Analyst — Pharma Manufacturing Intelligence",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_BASE = Path(__file__).parent.parent
_FRONTEND = _BASE / "frontend"
_SCHEMA_PATH = _BASE / "schema.md"

if _FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=str(_FRONTEND)), name="static")


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=200,
        content={
            "sql": None,
            "results": [],
            "row_count": 0,
            "chart": None,
            "explanation": "",
            "error": f"Server error: {str(exc)[:300]}",
        },
    )


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.monotonic()
    response = await call_next(request)
    ms = int((time.monotonic() - start) * 1000)
    user = request.headers.get("X-User", "anonymous")
    print(f"[{response.status_code}] {request.method} {request.url.path} — {ms}ms user={user}")
    return response


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def serve_ui():
    index = _FRONTEND / "index.html"
    if index.exists():
        return FileResponse(str(index))
    return HTMLResponse("<h1>AI Data Analyst</h1><p>Frontend not built yet.</p>")


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    return HealthResponse(
        status="ok",
        api=True,
        db=check_db_health(),
        ollama=check_ollama_health(),
        keycloak=check_keycloak_health(),
        chatgpt=check_external_health("chatgpt"),
        groq=check_external_health("groq"),
    )


@app.get("/schema", response_model=SchemaResponse, tags=["Data"])
async def get_schema(user: dict = Depends(get_current_user)):
    if not _SCHEMA_PATH.exists():
        return SchemaResponse(schema_md="Schema file not found.", columns=[])
    content = _SCHEMA_PATH.read_text(encoding="utf-8")
    cols = []
    for line in content.splitlines():
        if line.startswith("| ") and "---" not in line and "Column" not in line:
            parts = [p.strip() for p in line.split("|")]
            if len(parts) > 1 and parts[1]:
                cols.append(parts[1])
    return SchemaResponse(schema_md=content, columns=cols)


@app.post("/chat", response_model=ChatResponse, tags=["Chat"])
async def chat(
    body: ChatRequest,
    user: dict = Depends(get_current_user),
):
    history = [{"role": m.role, "content": m.content} for m in body.history]
    return handle_chat(body.message, user["username"], history, body.engine, body.module)


# ── Dashboard endpoints ─────────────────────────────────────────────

@app.get("/api/dashboard/batch", response_model=DashboardResponse, tags=["Dashboard"])
async def dashboard_batch(request: Request, user: dict = Depends(get_current_user)):
    filters = dict(request.query_params)
    return get_batch_dashboard(filters if filters else None)


@app.get("/api/dashboard/mes", response_model=DashboardResponse, tags=["Dashboard"])
async def dashboard_mes(request: Request, user: dict = Depends(get_current_user)):
    filters = dict(request.query_params)
    return get_mes_dashboard(filters if filters else None)


@app.get("/api/dashboard/cip", response_model=DashboardResponse, tags=["Dashboard"])
async def dashboard_cip(request: Request, user: dict = Depends(get_current_user)):
    filters = dict(request.query_params)
    return get_cip_dashboard(filters if filters else None)


@app.get("/api/filters/{module}", tags=["Dashboard"])
async def filters(module: str, user: dict = Depends(get_current_user)):
    if module not in ("batch", "mes", "cip"):
        return JSONResponse(content={"error": "Invalid module"}, status_code=400)
    return get_filter_options(module)


# ── Research endpoints ──────────────────────────────────────────────

@app.get("/api/research/survey/definition", tags=["Research"])
async def survey_definition():
    return SURVEY_DEFINITION


@app.post("/api/research/survey/submit", tags=["Research"])
async def survey_submit(request: Request):
    body = await request.json()
    answers = body.get("answers", body)
    return submit_response(answers)


@app.get("/api/research/survey/results", tags=["Research"])
async def survey_results(user: dict = Depends(get_current_user)):
    return get_survey_results()


@app.get("/api/research/survey/export", tags=["Research"])
async def survey_export(user: dict = Depends(get_current_user)):
    return {"responses": get_raw_responses()}


@app.get("/api/research/benchmark/models", tags=["Research"])
async def benchmark_models(user: dict = Depends(get_current_user)):
    return {"models": list_available_models()}


@app.get("/api/research/benchmark/questions", tags=["Research"])
async def benchmark_questions(user: dict = Depends(get_current_user)):
    import json
    questions = json.loads(_QUESTIONS_PATH.read_text(encoding="utf-8"))
    return {"questions": questions, "total": len(questions)}


@app.get("/api/research/benchmark/results", tags=["Research"])
async def benchmark_results(user: dict = Depends(get_current_user)):
    latest = get_latest_results()
    all_runs = get_all_runs()
    return {
        "latest": latest,
        "run_count": len(all_runs),
        "run_timestamps": [r.get("run_ts") for r in all_runs],
    }


@app.post("/api/research/benchmark/run", tags=["Research"])
async def benchmark_run(request: Request, user: dict = Depends(get_current_user)):
    import asyncio
    body = await request.json()
    models = body.get("models")  # None = all available
    question_ids = body.get("question_ids")  # None = all questions

    # Run in background thread to avoid blocking
    loop = asyncio.get_event_loop()
    try:
        results = await loop.run_in_executor(
            None,
            lambda: run_benchmark(models=models, question_ids=question_ids)
        )
        return {"status": "completed", "results": results}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "error": str(e)})


@app.get("/api/research/audit/stats", tags=["Research"])
async def audit_stats(user: dict = Depends(get_current_user)):
    """Return aggregate stats from the audit log for research analytics."""
    entries = read_log_entries(limit=5000)
    if not entries:
        return {"total_queries": 0}

    n = len(entries)
    engines = {}
    modules = {}
    errors = 0
    tps_vals = []
    ttft_vals = []

    for e in entries:
        eng = e.get("engine", "unknown")
        engines[eng] = engines.get(eng, 0) + 1
        mod = e.get("module", "unknown")
        modules[mod] = modules.get(mod, 0) + 1
        if e.get("error"):
            errors += 1
        if e.get("tps", 0) > 0:
            tps_vals.append(e["tps"])
        if e.get("ttft_ms", 0) > 0:
            ttft_vals.append(e["ttft_ms"])

    return {
        "total_queries": n,
        "error_rate_pct": round(errors * 100.0 / n, 2),
        "by_engine": engines,
        "by_module": modules,
        "avg_tps": round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else None,
        "avg_ttft_ms": round(sum(ttft_vals) / len(ttft_vals), 1) if ttft_vals else None,
        "recent_entries": entries[-20:],
    }


# ── Auth proxy ──────────────────────────────────────────────────────

@app.post("/api/token", tags=["Auth"], include_in_schema=True)
async def proxy_token(request: Request):
    import httpx
    form = await request.form()
    kc_url = os.getenv("KEYCLOAK_URL", "http://localhost:8080")
    realm = os.getenv("KEYCLOAK_REALM", "pharma-analyst")
    client_id = os.getenv("KEYCLOAK_CLIENT_ID", "ai-data-analyst")
    client_secret = os.getenv("KEYCLOAK_CLIENT_SECRET", "")

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{kc_url}/realms/{realm}/protocol/openid-connect/token",
                data={
                    "grant_type": "password",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "username": form.get("username", ""),
                    "password": form.get("password", ""),
                    "scope": "openid",
                },
                timeout=10.0,
            )
        return JSONResponse(content=resp.json(), status_code=resp.status_code)
    except Exception as e:
        return JSONResponse(content={"error": str(e)}, status_code=503)
