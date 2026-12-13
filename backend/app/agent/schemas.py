"""Pydantic schemas for the FinAudit LangGraph agent inputs, outputs, and traces.

This module defines the structured LLM response models (`RouterClassification`,
`IntakeExtraction`, `StructuredExplanation`), checkpoint-derived `TraceStep`,
and final `AgentOutput` returned by the agent runner and CLI demo.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field


class RouterClassification(BaseModel):
    """Structured LLM classification deciding between audit and policy_qa modes."""

    mode: Literal["audit", "policy_qa"]
    rationale: str = Field(default="")


class IntakeExtraction(BaseModel):
    """Structured extraction from plain-English remittance requests."""

    request_id: str | None = None
    direction: Literal["outward", "inward"] | None = None
    customer_id: str | None = None
    kyc_tier: int | None = Field(default=None, ge=1, le=3)
    residency: str | None = None
    beneficiary_name: str | None = None
    beneficiary_country: str | None = None
    beneficiary_is_new: bool | None = None
    amount: str | None = None
    currency: str | None = None
    purpose_code: str | None = None
    documents: list[str] = Field(default_factory=list)
    fy_to_date_usd: str = "0.00"
    notes: str = ""
    missing_fields: list[str] = Field(default_factory=list)


class ExplanationReason(BaseModel):
    """Single rule-cited explanation item inside a compliance or Q&A response."""

    rule_id: str
    text: str


class StructuredExplanation(BaseModel):
    """Structured JSON explanation produced by the LLM or deterministic template."""

    summary: str
    reasons: list[ExplanationReason] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


class TraceStep(BaseModel):
    """Single graph execution step reconstructed by diffing consecutive checkpoints."""

    name: str
    start_time: str
    duration_ms: float
    key_state_change: dict[str, Any] = Field(default_factory=dict)


class AgentOutput(BaseModel):
    """Final structured output returned after running the FinAudit agent graph."""

    mode: Literal["audit", "policy_qa"]
    status: Literal["COMPLETED", "NEEDS_INFO"]
    missing_fields: list[str] = Field(default_factory=list)
    verdict: Literal["APPROVED", "NEEDS_REVIEW", "REJECTED"] | None = None
    risk_score: int | None = None
    explanation: StructuredExplanation | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)
    tool_evidence: dict[str, Any] = Field(default_factory=dict)
    explanation_source: Literal["llm", "template", "none"] = "none"
    degraded: bool = False
    degraded_reason: str | None = None
    llm_calls: int = 0
    tokens_used: int = 0
    latency_ms: float = 0.0
    trace: list[TraceStep] = Field(default_factory=list)
