"""Plain human-review workflow service for `pending_review` compliance cases (Phase 6).

Supports `approve`, `reject`, and `request_info`, requiring both a non-empty reviewer
name and a written reason, updating `cases` + `transfers`, and logging to `audit_log`.
"""

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Beneficiary, Case, Transfer, utc_now
from app.services.audit_log import append_audit_event

ReviewAction = Literal["approve", "reject", "request_info"]
_REVIEWABLE_STATUSES = {"pending_review", "info_requested", "OPEN"}
_ACTION_MAP: dict[str, tuple[str, str, str | None]] = {
    "approve": ("approved", "approved", "APPROVED"),
    "reject": ("rejected", "rejected", "REJECTED"),
    "request_info": ("info_requested", "info_requested", None),
}


class ReviewResult(BaseModel):
    """Structured outcome returned after recording a human reviewer decision."""

    case_id: int
    request_id: str
    previous_status: str
    status: str
    final_decision: str
    reviewer: str
    reason: str
    reviewed_at: datetime
    audit_log_entry_hash: str


def find_case(session: Session, case_ref: int | str) -> Case:
    """Locate a Case row by integer `id` or string `request_id`."""
    row: Case | None = None
    if isinstance(case_ref, int) or (isinstance(case_ref, str) and case_ref.isdigit()):
        row = session.get(Case, int(case_ref))
    if row is None:
        row = session.scalar(select(Case).where(Case.request_id == str(case_ref)))
    if row is None:
        raise LookupError(f"Case not found: {case_ref!r}")
    return row


def review_case(
    session: Session,
    case_ref: int | str,
    *,
    action: ReviewAction,
    reviewer: str,
    reason: str,
) -> ReviewResult:
    """Apply a human review decision (`approve`, `reject`, or `request_info`) to a case."""
    if action not in _ACTION_MAP:
        raise ValueError(
            f"Unsupported review action {action!r}; use approve, reject, or request_info."
        )
    cleaned_reviewer = (reviewer or "").strip()
    if not cleaned_reviewer:
        raise ValueError("Reviewer name is required.")
    cleaned_reason = (reason or "").strip()
    if not cleaned_reason:
        raise ValueError("Written reason is required.")

    case_row = find_case(session, case_ref)
    if case_row.status not in _REVIEWABLE_STATUSES:
        raise ValueError(
            f"Case {case_row.request_id} has status {case_row.status!r} and cannot be reviewed."
        )

    previous_status = case_row.status
    new_status, final_decision, transfer_status = _ACTION_MAP[action]
    now_ts = utc_now()

    case_row.status = new_status
    case_row.final_decision = final_decision
    case_row.reviewer = cleaned_reviewer
    case_row.review_reason = cleaned_reason
    case_row.reviewed_at = now_ts

    tx_row = session.scalar(select(Transfer).where(Transfer.request_id == case_row.request_id))
    if tx_row is not None and transfer_status is not None:
        tx_row.status = transfer_status

    if action == "approve":
        req_data = json.loads(case_row.request_json)
        ben = req_data.get("beneficiary", {})
        ben_name = str(ben.get("name", "")).strip()
        ben_country = str(ben.get("country", "")).strip()
        if ben_name:
            exists = session.scalar(
                select(Beneficiary).where(
                    Beneficiary.customer_id == case_row.customer_id,
                    Beneficiary.name == ben_name,
                )
            )
            if exists is None:
                session.add(
                    Beneficiary(
                        customer_id=case_row.customer_id,
                        name=ben_name,
                        country=ben_country or "XX",
                    )
                )

    session.flush()
    log_entry = append_audit_event(
        session,
        event_type="REVIEW_ACTION",
        actor=cleaned_reviewer,
        case_id=case_row.id,
        payload={
            "request_id": case_row.request_id,
            "action": action,
            "final_decision": final_decision,
            "previous_status": previous_status,
            "new_status": new_status,
            "reviewer": cleaned_reviewer,
            "reason": cleaned_reason,
            "reviewed_at": now_ts.isoformat(),
        },
    )

    return ReviewResult(
        case_id=case_row.id,
        request_id=case_row.request_id,
        previous_status=previous_status,
        status=new_status,
        final_decision=final_decision,
        reviewer=cleaned_reviewer,
        reason=cleaned_reason,
        reviewed_at=now_ts,
        audit_log_entry_hash=log_entry.entry_hash,
    )
