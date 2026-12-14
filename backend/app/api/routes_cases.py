"""FastAPI routes for cases, review, PDF export, audit-log verify, metrics, and evals."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy import func, select

from app.api.schemas import (
    CaseDetailResponse,
    CaseListResponse,
    CaseSummaryItem,
    EvalsLatestResponse,
    MetricsResponse,
    ReviewRequestBody,
)
from app.api.security import ApiHttpError, ReadAuth, WriteAuth, get_app_settings
from app.core.config import BACKEND_DIR, Settings
from app.core.llm import get_daily_llm_calls
from app.db.models import Case
from app.db.session import session_scope
from app.rag.retrieval import get_rule
from app.services.audit_log import ChainVerificationResult, verify_chain
from app.services.pdf_export import generate_case_pdf
from app.services.review import ReviewResult, find_case, review_case

router = APIRouter(prefix="/v1", tags=["compliance"])
EVALS_DIR = BACKEND_DIR.parent / "evals"


def _to_summary(row: Case) -> CaseSummaryItem:
    return CaseSummaryItem(
        case_id=row.id,
        request_id=row.request_id,
        customer_id=row.customer_id,
        verdict=row.verdict,
        risk_score=row.risk_score,
        tier=row.tier,
        rule_ids=json.loads(row.rule_ids_json),
        status=row.status,
        final_decision=row.final_decision,
        reviewer=row.reviewer,
        explanation_source=row.explanation_source,
        llm_calls=row.llm_calls,
        latency_ms=row.latency_ms,
        config_version=row.config_version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _load_eval_summary(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data.pop("records", None)
    return data if isinstance(data, dict) else None


@router.get("/cases", response_model=CaseListResponse, dependencies=[ReadAuth])
def list_cases(
    request: Request,
    verdict: str | None = None,
    tier: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> CaseListResponse:
    """List persisted compliance cases with optional verdict, tier, and status filters."""
    settings: Settings = get_app_settings(request)
    bounded_limit = max(1, min(limit, 500))
    bounded_offset = max(0, offset)

    filters = []
    if verdict:
        filters.append(Case.verdict == verdict.strip().upper())
    if tier:
        filters.append(Case.tier == tier.strip().upper())
    if status:
        filters.append(Case.status == status.strip())

    with session_scope(settings=settings) as session:
        count_stmt = select(func.count()).select_from(Case)
        rows_stmt = select(Case).order_by(Case.id.desc())
        if filters:
            count_stmt = count_stmt.where(*filters)
            rows_stmt = rows_stmt.where(*filters)
        total = int(session.scalar(count_stmt) or 0)
        rows = list(session.scalars(rows_stmt.offset(bounded_offset).limit(bounded_limit)).all())

    return CaseListResponse(total=total, items=[_to_summary(row) for row in rows])


@router.get("/cases/{case_ref}", response_model=CaseDetailResponse, dependencies=[ReadAuth])
def get_case_detail(request: Request, case_ref: str) -> CaseDetailResponse:
    """Retrieve full persisted details for a case by integer ID or `request_id`."""
    settings: Settings = get_app_settings(request)
    with session_scope(settings=settings) as session:
        try:
            row = find_case(session, case_ref)
        except LookupError as exc:
            raise ApiHttpError(
                status_code=404, error_code="CASE_NOT_FOUND", message=str(exc)
            ) from exc

        base = _to_summary(row)
        decision = json.loads(row.decision_json) if row.decision_json else {}
        citations: list[dict[str, Any]] = []
        for rid in base.rule_ids:
            hit = get_rule(rid, settings=settings)
            if hit is not None:
                citations.append(
                    {
                        "rule_id": hit.rule_id,
                        "doc": hit.doc,
                        "title": hit.title,
                        "text": hit.text,
                    }
                )
        return CaseDetailResponse(
            **base.model_dump(),
            request=json.loads(row.request_json),
            decision=decision,
            explanation=json.loads(row.explanation_json),
            citations=citations,
            trace=json.loads(row.trace_json),
            review_reason=row.review_reason,
            reviewed_at=row.reviewed_at,
        )


@router.post("/cases/{case_ref}/review", response_model=ReviewResult, dependencies=[WriteAuth])
def post_case_review(
    request: Request,
    case_ref: str,
    body: ReviewRequestBody,
) -> ReviewResult:
    """Record human reviewer approval, rejection, or information request on a case."""
    settings: Settings = get_app_settings(request)
    with session_scope(settings=settings) as session:
        try:
            return review_case(
                session,
                case_ref,
                action=body.action,
                reviewer=body.reviewer,
                reason=body.reason,
            )
        except LookupError as exc:
            raise ApiHttpError(
                status_code=404, error_code="CASE_NOT_FOUND", message=str(exc)
            ) from exc
        except ValueError as exc:
            raise ApiHttpError(
                status_code=400, error_code="REVIEW_INVALID", message=str(exc)
            ) from exc


@router.get("/cases/{case_ref}/pdf", dependencies=[ReadAuth])
def get_case_pdf(request: Request, case_ref: str) -> Response:
    """Export a one-page ReportLab compliance dossier PDF for a persisted case."""
    settings: Settings = get_app_settings(request)
    with session_scope(settings=settings) as session:
        try:
            pdf_bytes = generate_case_pdf(session, case_ref)
        except LookupError as exc:
            raise ApiHttpError(
                status_code=404, error_code="CASE_NOT_FOUND", message=str(exc)
            ) from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="case_{case_ref}.pdf"'},
    )


@router.get("/audit-log/verify", response_model=ChainVerificationResult, dependencies=[ReadAuth])
def get_audit_log_verify(request: Request) -> ChainVerificationResult:
    """Verify the entire SHA-256 `audit_log` hash chain and report validity or break ID."""
    settings: Settings = get_app_settings(request)
    with session_scope(settings=settings) as session:
        return verify_chain(session)


@router.get("/metrics", response_model=MetricsResponse, dependencies=[ReadAuth])
def get_metrics(request: Request) -> MetricsResponse:
    """Return live verdict/tier/status counts and LLM call savings from SQLite cases."""
    settings: Settings = get_app_settings(request)
    verdicts: Counter[str] = Counter()
    tiers: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    llm_used = 0
    total_cases = 0

    with session_scope(settings=settings) as session:
        rows = session.execute(select(Case.verdict, Case.tier, Case.status, Case.llm_calls)).all()
        for verdict, tier, status_val, calls in rows:
            total_cases += 1
            verdicts[str(verdict)] += 1
            tiers[str(tier)] += 1
            statuses[str(status_val)] += 1
            llm_used += int(calls or 0)

    daily_used = get_daily_llm_calls()
    return MetricsResponse(
        total_cases=total_cases,
        counts_by_verdict=dict(sorted(verdicts.items())),
        counts_by_tier=dict(sorted(tiers.items())),
        counts_by_status=dict(sorted(statuses.items())),
        llm_calls_used=llm_used,
        llm_calls_saved=max(0, total_cases - llm_used),
        daily_llm_calls_used=daily_used,
        daily_llm_call_cap=settings.llm_daily_call_cap,
        degraded=daily_used >= settings.llm_daily_call_cap,
    )


@router.get("/evals/latest", response_model=EvalsLatestResponse, dependencies=[ReadAuth])
def get_evals_latest() -> EvalsLatestResponse:
    """Return latest saved evaluation summaries (`results_rules.json` and `results.json`)."""
    return EvalsLatestResponse(
        rules=_load_eval_summary(EVALS_DIR / "results_rules.json"),
        full=_load_eval_summary(EVALS_DIR / "results.json"),
    )
