"""Single audit entry point combining DB history, tiered triage, and hash-chained persistence.

`audit(request)` is the unified service entrypoint used by both batch mode and
the HTTP API: it loads customer history from SQLite (computing `fy_to_date_usd`
authoritatively), runs Tier 0/Tier 1 triage, saves the case, and logs the hash chain.
"""

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.intake import intake_node
from app.agent.schemas import StructuredExplanation, TraceStep
from app.core.config import Settings, get_settings
from app.core.llm import GeminiLLMClient, RunBudgetTracker
from app.db.models import Case
from app.db.repository import get_customer_history, save_audit_records
from app.db.session import session_scope
from app.rules.schemas import InputErrorResponse, RemittanceRequest
from app.services.audit_log import append_audit_event, record_config_version_if_changed
from app.services.triage import TriageOutcome, triage_request


class AuditResult(BaseModel):
    """Persisted audit outcome returned by `audit()`."""

    case_id: int
    request_id: str
    customer_id: str
    verdict: Literal["APPROVED", "NEEDS_REVIEW", "REJECTED"]
    risk_score: int
    tier: Literal["TIER_0", "TIER_1"]
    rule_ids: list[str]
    decision: dict[str, Any]
    explanation: StructuredExplanation
    explanation_source: Literal["llm", "template", "none"]
    degraded: bool = False
    degraded_reason: str | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)
    llm_calls: int = 0
    latency_ms: float = 0.0
    config_version: str
    status: str


def parse_audit_request(
    raw: RemittanceRequest | Mapping[str, Any] | str,
) -> RemittanceRequest | InputErrorResponse:
    """Validate raw JSON string, mapping, or model into `RemittanceRequest`."""
    if isinstance(raw, RemittanceRequest):
        return raw
    try:
        data = json.loads(raw) if isinstance(raw, str) else dict(raw)
        return RemittanceRequest.model_validate(data)
    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        return InputErrorResponse(
            error_code="INVALID_REQUEST",
            message=f"Invalid remittance request: {exc}",
        )


def persist_audit_outcome(
    req: RemittanceRequest,
    outcome: TriageOutcome,
    *,
    session: Session,
    extra_llm_calls: int = 0,
) -> AuditResult:
    """Persist case/transfer rows and append audit_log events when newly created."""
    already_exists = (
        session.scalar(select(Case.id).where(Case.request_id == req.request_id)) is not None
    )
    total_llm_calls = outcome.llm_calls + extra_llm_calls
    case_status = "pending_review" if outcome.verdict == "NEEDS_REVIEW" else outcome.verdict
    case_row = save_audit_records(
        session,
        request=req,
        decision=outcome.decision,
        tier=outcome.tier,
        rule_ids=outcome.rule_ids,
        explanation=outcome.explanation.model_dump(mode="json"),
        explanation_source=outcome.explanation_source,
        trace=[step.model_dump(mode="json") for step in outcome.trace],
        llm_calls=total_llm_calls,
        latency_ms=outcome.latency_ms,
        status=case_status,
    )
    if not already_exists:
        record_config_version_if_changed(
            session, config_version=outcome.config_version, actor="system"
        )
        append_audit_event(
            session,
            event_type="AUDIT_RUN",
            actor="system",
            case_id=case_row.id,
            payload={
                "request_id": req.request_id,
                "customer_id": req.customer.id,
                "amount_inr": str(outcome.decision.get("amount_inr", "")),
                "currency": req.currency,
                "config_version": outcome.config_version,
            },
        )
        append_audit_event(
            session,
            event_type="TIER_DECISION",
            actor="system",
            case_id=case_row.id,
            payload={
                "request_id": req.request_id,
                "tier": outcome.tier,
                "explanation_source": outcome.explanation_source,
                "llm_calls": total_llm_calls,
                "degraded": outcome.degraded,
            },
        )
        append_audit_event(
            session,
            event_type="VERDICT_RECORDED",
            actor="system",
            case_id=case_row.id,
            payload={
                "request_id": req.request_id,
                "verdict": outcome.verdict,
                "risk_score": outcome.risk_score,
                "rule_ids": outcome.rule_ids,
                "status": case_row.status,
                "config_version": outcome.config_version,
            },
        )

    return AuditResult(
        case_id=case_row.id,
        request_id=req.request_id,
        customer_id=req.customer.id,
        verdict=outcome.verdict,
        risk_score=outcome.risk_score,
        tier=outcome.tier,
        rule_ids=outcome.rule_ids,
        decision=outcome.decision,
        explanation=outcome.explanation,
        explanation_source=outcome.explanation_source,
        degraded=outcome.degraded,
        degraded_reason=outcome.degraded_reason,
        citations=outcome.citations,
        trace=outcome.trace,
        llm_calls=total_llm_calls,
        latency_ms=outcome.latency_ms,
        config_version=outcome.config_version,
        status=case_row.status,
    )


def _run_with_session(
    req: RemittanceRequest,
    session: Session,
    *,
    settings: Settings,
    llm_client: GeminiLLMClient | None,
    as_of: datetime | None,
    extra_llm_calls: int = 0,
) -> AuditResult | InputErrorResponse:
    history = get_customer_history(session, req.customer.id, as_of=as_of)
    outcome = triage_request(req, history=history, settings=settings, llm_client=llm_client)
    if isinstance(outcome, InputErrorResponse):
        return outcome
    return persist_audit_outcome(
        req, outcome, session=session, extra_llm_calls=extra_llm_calls
    )


def audit(
    request: RemittanceRequest | Mapping[str, Any] | str,
    *,
    session: Session | None = None,
    settings: Settings | None = None,
    llm_client: GeminiLLMClient | None = None,
    as_of: datetime | None = None,
) -> AuditResult | InputErrorResponse:
    """Run DB-backed tiered triage on JSON, dict, or plain-English text and persist case."""
    cfg = settings or get_settings()
    extra_calls = 0

    if isinstance(request, str) and not request.lstrip().startswith(("{", "[")):
        llm = llm_client or GeminiLLMClient(settings=cfg)
        tracker = RunBudgetTracker(max_calls=cfg.llm_run_call_budget)
        ext = intake_node({"raw_input": request}, llm=llm, tracker=tracker)
        extra_calls = tracker.calls
        if ext.get("status") != "COMPLETED" or not ext.get("request"):
            return InputErrorResponse(
                error_code="NEEDS_INFO",
                message="Could not extract a complete remittance request from text.",
                errors=[
                    {
                        "missing_fields": ext.get("missing_fields", []),
                        "degraded": bool(tracker.last_error_code),
                        "degraded_reason": tracker.last_error_code,
                    }
                ],
            )
        parsed: RemittanceRequest | InputErrorResponse = parse_audit_request(ext["request"])
    else:
        parsed = parse_audit_request(request)

    if isinstance(parsed, InputErrorResponse):
        return parsed

    if session is not None:
        return _run_with_session(
            parsed,
            session,
            settings=cfg,
            llm_client=llm_client,
            as_of=as_of,
            extra_llm_calls=extra_calls,
        )

    with session_scope(settings=cfg) as active_session:
        return _run_with_session(
            parsed,
            active_session,
            settings=cfg,
            llm_client=llm_client,
            as_of=as_of,
            extra_llm_calls=extra_calls,
        )
