"""Pydantic request, response, and error schemas for the FinAudit FastAPI layer."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agent.schemas import ExplanationReason


class ErrorEnvelope(BaseModel):
    """Consistent error envelope returned across all API error responses."""

    error_code: str
    message: str
    details: Any = None
    request_id: str


class HealthResponse(BaseModel):
    """Schema returned by the `/healthz` liveness probe."""

    status: str
    version: str


class ReviewRequestBody(BaseModel):
    """Payload submitted to record a human compliance decision on a flagged case."""

    action: Literal["approve", "reject", "request_info"]
    reviewer: str = Field(..., min_length=1, max_length=128)
    reason: str = Field(..., min_length=1, max_length=2000)


class PolicyAskRequest(BaseModel):
    """Question submitted to the policy Q&A RAG endpoint."""

    question: str = Field(..., min_length=3, max_length=2000)


class PolicyAskResponse(BaseModel):
    """Rule-cited compliance answer returned by `POST /v1/policy/ask`."""

    question: str
    summary: str
    reasons: list[ExplanationReason] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    explanation_source: Literal["llm", "template", "none"]
    degraded: bool = False
    degraded_reason: str | None = None
    llm_calls: int = 0
    latency_ms: float = 0.0


class CaseSummaryItem(BaseModel):
    """Compact case row returned by `GET /v1/cases`."""

    case_id: int
    request_id: str
    customer_id: str
    verdict: str
    risk_score: int
    tier: str
    rule_ids: list[str]
    status: str
    final_decision: str | None = None
    reviewer: str | None = None
    explanation_source: str
    llm_calls: int
    latency_ms: float
    config_version: str
    created_at: datetime
    updated_at: datetime


class CaseListResponse(BaseModel):
    """Filtered list of persisted compliance cases."""

    total: int
    items: list[CaseSummaryItem]


class CaseDetailResponse(CaseSummaryItem):
    """Full persisted case record including request, decision, citations, and review notes."""

    request: dict[str, Any]
    decision: dict[str, Any] = Field(default_factory=dict)
    explanation: dict[str, Any]
    citations: list[dict[str, Any]] = Field(default_factory=list)
    trace: list[dict[str, Any]]
    review_reason: str | None = None
    reviewed_at: datetime | None = None


class MetricsResponse(BaseModel):
    """Operational metrics aggregated from persisted cases and daily LLM counters."""

    total_cases: int
    counts_by_verdict: dict[str, int]
    counts_by_tier: dict[str, int]
    counts_by_status: dict[str, int]
    llm_calls_used: int
    llm_calls_saved: int
    daily_llm_calls_used: int
    daily_llm_call_cap: int
    degraded: bool


class EvalsLatestResponse(BaseModel):
    """Latest committed evaluation summaries loaded from `evals/results*.json`."""

    rules: dict[str, Any] | None = None
    full: dict[str, Any] | None = None
