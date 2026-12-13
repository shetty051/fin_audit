"""Pure deterministic behavioural compliance detectors (Phase 5).

Detectors: `VEL-001`, `STR-001`, `BEN-001`, `RND-001`, and `COR-002`.
Each compares a normalized `RemittanceRequest` against database-derived `CustomerHistory`
using `Decimal` math and INR thresholds, returning `CheckResult` with no I/O or LLM calls.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.rules.money import format_inr, round_money, to_decimal
from app.rules.sanctions import normalize_name
from app.rules.schemas import CheckResult, CustomerHistory, NormalizedAmounts, RemittanceRequest


def _ref_now(history: CustomerHistory) -> datetime:
    ts = history.as_of or datetime.now(tz=UTC)
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)


def _norm_ts(ts: datetime) -> datetime:
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)


def check_velocity(
    request: RemittanceRequest, normalized: NormalizedAmounts,
    history: CustomerHistory, config: dict[str, Any],
) -> CheckResult:
    """VEL-001: Flag excessive outward transfers within a rolling 24-hour window."""
    thr = config["review_thresholds_inr"]
    window_hours = int(thr["velocity_window_hours"]["value"])
    max_tx_count = int(thr["velocity_max_tx_count"]["value"])
    if request.direction != "outward":
        return CheckResult(
            rule_id="VEL-001",
            status="pass",
            summary="Inward remittance is exempt from outward velocity limits.",
            details={"direction": request.direction, "window_hours": window_hours},
        )
    now = _ref_now(history)
    cutoff = now - timedelta(hours=window_hours)
    recent_out = [
        tx for tx in history.recent_transfers
        if tx.direction == "outward" and cutoff <= _norm_ts(tx.created_at) <= now
    ]
    projected = len(recent_out) + 1
    details = {
        "window_hours": window_hours,
        "prior_tx_count": len(recent_out),
        "projected_tx_count": projected,
        "max_tx_count": max_tx_count,
        "amount_inr": normalized.amount_inr,
    }
    if projected > max_tx_count:
        msg = (
            f"Customer velocity of {projected} outward transfers in {window_hours}h "
            f"exceeds threshold {max_tx_count}."
        )
        return CheckResult(rule_id="VEL-001", status="warn", summary=msg, details=details)
    msg = f"Outward velocity {projected} of {max_tx_count} allowed within {window_hours}h."
    return CheckResult(rule_id="VEL-001", status="pass", summary=msg, details=details)


def check_structuring(
    request: RemittanceRequest, normalized: NormalizedAmounts,
    history: CustomerHistory, config: dict[str, Any],
) -> CheckResult:
    """STR-001: Detect multiple sub-threshold outward transfers aggregating past review cap."""
    thr = config["review_thresholds_inr"]
    lookback_days = int(thr["structuring_lookback_days"]["value"])
    threshold_inr = round_money(to_decimal(thr["structuring_window_threshold_inr"]["value"]))
    min_tx_count = int(thr["structuring_min_tx_count"]["value"])
    if request.direction != "outward":
        return CheckResult(
            rule_id="STR-001",
            status="pass",
            summary="Inward remittance is exempt from outward structuring checks.",
            details={"direction": request.direction},
        )
    now = _ref_now(history)
    cutoff = now - timedelta(days=lookback_days)
    sub_amounts = [
        tx.amount_inr for tx in history.recent_transfers
        if tx.direction == "outward" and tx.status != "REJECTED"
        and cutoff <= _norm_ts(tx.created_at) <= now
        and Decimal("0") < tx.amount_inr < threshold_inr
    ]
    if Decimal("0") < normalized.amount_inr < threshold_inr:
        sub_amounts.append(normalized.amount_inr)
    sub_count = len(sub_amounts)
    cumulative_inr = round_money(sum(sub_amounts, Decimal("0.00")))
    details = {
        "lookback_days": lookback_days,
        "sub_threshold_tx_count": sub_count,
        "min_tx_count": min_tx_count,
        "cumulative_sub_threshold_inr": cumulative_inr,
        "window_threshold_inr": threshold_inr,
    }
    hit = (
        normalized.amount_inr < threshold_inr
        and sub_count >= min_tx_count
        and cumulative_inr >= threshold_inr
    )
    if hit:
        msg = (
            f"Potential structuring: {sub_count} sub-threshold transfers in {lookback_days} days "
            f"total {format_inr(cumulative_inr)} (>= {format_inr(threshold_inr)})."
        )
        return CheckResult(rule_id="STR-001", status="warn", summary=msg, details=details)
    msg = (
        f"No structuring pattern detected over {lookback_days} days "
        f"({sub_count} transfers totaling {format_inr(cumulative_inr)})."
    )
    return CheckResult(rule_id="STR-001", status="pass", summary=msg, details=details)


def check_new_beneficiary_high_value(
    request: RemittanceRequest,
    normalized: NormalizedAmounts,
    history: CustomerHistory,
    config: dict[str, Any],
) -> CheckResult:
    """BEN-001: Flag high-value transfers sent to a new or previously unseen beneficiary."""
    thr = config["review_thresholds_inr"]
    high_value_inr = round_money(to_decimal(thr["new_beneficiary_high_value_inr"]["value"]))
    norm_ben = normalize_name(request.beneficiary.name)
    is_new_ben = (
        request.beneficiary.is_new or (norm_ben not in history.known_beneficiaries)
        if history.known_beneficiaries
        else request.beneficiary.is_new
    )
    details = {
        "is_new_beneficiary": is_new_ben,
        "amount_inr": normalized.amount_inr,
        "high_value_threshold_inr": high_value_inr,
    }
    if is_new_ben and normalized.amount_inr >= high_value_inr:
        msg = (
            f"High-value transfer {format_inr(normalized.amount_inr)} to new beneficiary "
            f"exceeds threshold {format_inr(high_value_inr)}."
        )
        return CheckResult(rule_id="BEN-001", status="warn", summary=msg, details=details)
    msg = (
        f"New-beneficiary check passed ({format_inr(normalized.amount_inr)}, is_new={is_new_ben})."
    )
    return CheckResult(rule_id="BEN-001", status="pass", summary=msg, details=details)


def check_round_tripping(
    request: RemittanceRequest,
    normalized: NormalizedAmounts,
    history: CustomerHistory,
    config: dict[str, Any],
) -> CheckResult:
    """RND-001: Flag opposite-direction transfers of similar value within a short window."""
    thr = config["review_thresholds_inr"]
    window_days = int(thr["round_trip_window_days"]["value"])
    tolerance_pct = to_decimal(thr["round_trip_tolerance_pct"]["value"])
    min_inr = round_money(to_decimal(thr["round_trip_min_inr"]["value"]))
    if normalized.amount_inr < min_inr:
        return CheckResult(
            rule_id="RND-001",
            status="pass",
            summary=f"Amount {format_inr(normalized.amount_inr)} below round-trip floor.",
            details={"amount_inr": normalized.amount_inr, "min_inr": min_inr},
        )
    now = _ref_now(history)
    cutoff = now - timedelta(days=window_days)
    tolerance_band = normalized.amount_inr * tolerance_pct / Decimal("100")
    matches = [
        tx for tx in history.recent_transfers
        if tx.direction != request.direction and tx.status != "REJECTED"
        and cutoff <= _norm_ts(tx.created_at) <= now
        and abs(tx.amount_inr - normalized.amount_inr) <= tolerance_band
    ]
    details = {
        "window_days": window_days,
        "tolerance_pct": str(tolerance_pct),
        "matching_opposite_tx_ids": [tx.request_id for tx in matches],
        "amount_inr": normalized.amount_inr,
    }
    if matches:
        first = matches[0]
        msg = (
            f"Potential round-tripping: {request.direction} transfer "
            f"{format_inr(normalized.amount_inr)} mirrors {first.direction} transfer "
            f"{first.request_id} ({format_inr(first.amount_inr)}) within {window_days} days."
        )
        return CheckResult(rule_id="RND-001", status="warn", summary=msg, details=details)
    return CheckResult(
        rule_id="RND-001",
        status="pass",
        summary=f"No opposite-direction round-tripping detected within {window_days} days.",
        details=details,
    )


def check_corridor_change(
    request: RemittanceRequest,
    normalized: NormalizedAmounts,
    history: CustomerHistory,
    config: dict[str, Any],
) -> CheckResult:
    """COR-002: Flag sudden transfer to an unseen country when prior corridor history exists."""
    thr = config["review_thresholds_inr"]
    min_history = int(thr["corridor_change_min_history"]["value"])
    country = request.beneficiary.country
    prior_countries = sorted(history.prior_countries)
    prior_count = len(history.recent_transfers)
    details = {
        "country": country,
        "prior_countries": prior_countries,
        "prior_transfer_count": prior_count,
        "min_history": min_history,
        "amount_inr": normalized.amount_inr,
    }
    if prior_count >= min_history and prior_countries and country not in history.prior_countries:
        return CheckResult(
            rule_id="COR-002",
            status="warn",
            summary=(
                f"Sudden corridor change: '{country}' has never appeared in customer's "
                f"{prior_count} prior transfers ({', '.join(prior_countries)})."
            ),
            details=details,
        )
    return CheckResult(
        rule_id="COR-002",
        status="pass",
        summary=f"Corridor '{country}' consistent with customer history.",
        details=details,
    )


def run_behavioural_detectors(
    request: RemittanceRequest,
    normalized: NormalizedAmounts,
    history: CustomerHistory,
    config: dict[str, Any],
) -> list[CheckResult]:
    """Run all five deterministic behavioural compliance detectors."""
    return [
        check_velocity(request, normalized, history, config),
        check_structuring(request, normalized, history, config),
        check_new_beneficiary_high_value(request, normalized, history, config),
        check_round_tripping(request, normalized, history, config),
        check_corridor_change(request, normalized, history, config),
    ]
