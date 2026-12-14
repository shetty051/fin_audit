"""Database repository functions for customer history lookup and case persistence.

Computes financial-year outward USD utilization (`fy_to_date_usd`), recent
transfer windows, known beneficiaries, and prior corridors directly from SQLite/SQL,
and persists evaluated `Case` and `Transfer` records.
"""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Beneficiary, Case, Customer, Transfer, utc_now
from app.rules.money import round_money, to_decimal
from app.rules.sanctions import normalize_name
from app.rules.schemas import CustomerHistory, HistoricalTransfer, RemittanceRequest


def compute_fy_start(as_of: datetime) -> datetime:
    """Return the April 1 UTC start of the financial year containing `as_of`."""
    ref = as_of if as_of.tzinfo is not None else as_of.replace(tzinfo=UTC)
    fy_year = ref.year if ref.month >= 4 else ref.year - 1
    return datetime(fy_year, 4, 1, 0, 0, 0, tzinfo=UTC)


def get_customer_history(
    session: Session,
    customer_id: str,
    *,
    as_of: datetime | None = None,
    lookback_days: int = 30,
) -> CustomerHistory:
    """Query the database for FY-to-date USD total, recent transfers, and prior corridors."""
    now = as_of or utc_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    fy_start = compute_fy_start(now)
    window_start = now - timedelta(days=lookback_days)

    tx_rows = session.scalars(
        select(Transfer)
        .where(Transfer.customer_id == customer_id)
        .order_by(Transfer.created_at.asc())
    ).all()

    fy_total = Decimal("0.00")
    recent: list[HistoricalTransfer] = []
    prior_countries: set[str] = set()
    known_bens: set[str] = set()

    for row in tx_rows:
        created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)
        if row.direction == "outward" and row.status == "APPROVED" and fy_start <= created <= now:
            fy_total += to_decimal(row.amount_usd)

        prior_countries.add(row.beneficiary_country.upper())
        norm_ben = normalize_name(row.beneficiary_name)
        if norm_ben:
            known_bens.add(norm_ben)

        if window_start <= created <= now:
            recent.append(
                HistoricalTransfer(
                    request_id=row.request_id,
                    direction=row.direction,  # type: ignore[arg-type]
                    amount_inr=to_decimal(row.amount_inr),
                    amount_usd=to_decimal(row.amount_usd),
                    beneficiary_name=row.beneficiary_name,
                    beneficiary_country=row.beneficiary_country,
                    status=row.status,
                    created_at=created,
                )
            )

    ben_rows = session.scalars(
        select(Beneficiary).where(Beneficiary.customer_id == customer_id)
    ).all()
    for ben in ben_rows:
        norm_ben = normalize_name(ben.name)
        if norm_ben:
            known_bens.add(norm_ben)

    return CustomerHistory(
        fy_to_date_usd=round_money(fy_total),
        recent_transfers=tuple(recent),
        known_beneficiaries=frozenset(known_bens),
        prior_countries=frozenset(prior_countries),
        as_of=now,
    )


def ensure_customer(session: Session, request: RemittanceRequest) -> Customer:
    """Fetch an existing Customer row or insert a new one from the request profile."""
    existing = session.get(Customer, request.customer.id)
    if existing is not None:
        return existing
    customer = Customer(
        id=request.customer.id,
        kyc_tier=request.customer.kyc_tier,
        residency=request.customer.residency,
    )
    session.add(customer)
    session.flush()
    return customer


def save_audit_records(
    session: Session,
    *,
    request: RemittanceRequest,
    decision: dict[str, Any],
    tier: str,
    rule_ids: list[str],
    explanation: dict[str, Any],
    explanation_source: str,
    trace: list[dict[str, Any]],
    llm_calls: int,
    latency_ms: float,
    status: str,
) -> Case:
    """Persist Customer, Case, Transfer, and (if approved) Beneficiary records."""
    ensure_customer(session, request)

    existing_case = session.scalar(select(Case).where(Case.request_id == request.request_id))
    if existing_case is not None:
        return existing_case

    case_row = Case(
        request_id=request.request_id,
        customer_id=request.customer.id,
        request_json=request.model_dump_json(),
        verdict=str(decision["verdict"]),
        risk_score=int(decision["risk_score"]),
        rule_ids_json=json.dumps(rule_ids),
        tier=tier,
        explanation_json=json.dumps(explanation),
        decision_json=json.dumps(decision),
        explanation_source=explanation_source,
        trace_json=json.dumps(trace),
        llm_calls=llm_calls,
        latency_ms=latency_ms,
        config_version=str(decision["config_version"]),
        status=status,
    )
    session.add(case_row)

    existing_tx = session.scalar(select(Transfer).where(Transfer.request_id == request.request_id))
    if existing_tx is None:
        session.add(
            Transfer(
                request_id=request.request_id,
                customer_id=request.customer.id,
                beneficiary_name=request.beneficiary.name,
                beneficiary_country=request.beneficiary.country,
                is_new_beneficiary=request.beneficiary.is_new,
                direction=request.direction,
                amount=f"{round_money(request.amount):.2f}",
                currency=request.currency,
                amount_inr=str(decision["amount_inr"]),
                amount_usd=str(decision["amount_usd"]),
                purpose_code=request.purpose_code,
                status=str(decision["verdict"]),
            )
        )

    if decision["verdict"] == "APPROVED":
        ben_exists = session.scalar(
            select(Beneficiary).where(
                Beneficiary.customer_id == request.customer.id,
                Beneficiary.name == request.beneficiary.name,
            )
        )
        if ben_exists is None:
            session.add(
                Beneficiary(
                    customer_id=request.customer.id,
                    name=request.beneficiary.name,
                    country=request.beneficiary.country,
                )
            )

    session.flush()
    return case_row
