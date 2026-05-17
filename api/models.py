from pydantic import BaseModel, Field
from typing import Any, Literal, Optional


class ChatMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatMessage] = []
    engine: Literal["local", "chatgpt", "groq"] = "local"
    module: Literal["batch", "mes", "cip"] = "batch"


class ChartData(BaseModel):
    chart_type: str
    title: str
    option: dict[str, Any]  # Full ECharts option object


class ChatResponse(BaseModel):
    sql: Optional[str] = None
    results: list[dict[str, Any]] = []
    row_count: int = 0
    chart: Optional[ChartData] = None
    explanation: str = ""
    error: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    api: bool = True
    db: bool = False
    ollama: bool = False
    keycloak: bool = False
    chatgpt: bool = False
    groq: bool = False


class SchemaResponse(BaseModel):
    schema_md: str
    table: str = "dbo.PharmaBatches"
    columns: list[str] = []


class DashboardKPI(BaseModel):
    label: str
    value: Any
    change: Optional[str] = None
    trend: Optional[str] = None  # "up", "down", "flat"


class DashboardChart(BaseModel):
    chart_type: str
    title: str
    option: dict[str, Any]


class DashboardResponse(BaseModel):
    kpis: list[DashboardKPI] = []
    charts: list[DashboardChart] = []
