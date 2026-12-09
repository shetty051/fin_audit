"""Pure deterministic rule functions for remittance compliance checks.

Each function evaluates one compliance rule family (`LIM-001`, `KYC-001`,
`PUR-001`, `COR-001`, `SAN-001`/`SAN-002`) using `Decimal` arithmetic and
normalized INR/USD amounts, returning a `CheckResult` with zero LLM calls.
"""

from typing import Any

from app.rules.money import format_inr, format_inr_with_usd, format_money, round_money, to_decimal
from app.rules.sanctions import WatchlistEntry, screen_name
from app.rules.schemas import CheckResult, NormalizedAmounts, RemittanceRequest


def check_annual_limit(
    request: RemittanceRequest,
    normalized: NormalizedAmounts,
    config: dict[str, Any],
) -> CheckResult:
    """LIM-001: Compare normalized USD amount + FY total against USD annual outward limit."""
    limit_usd = round_money(to_decimal(config["annual_limit_usd"]["value"]))
    amt_display = format_inr_with_usd(normalized.amount_inr, normalized.amount_usd)

    if request.direction == "inward":
        return CheckResult(
            rule_id="LIM-001",
            status="pass",
            summary=f"Inward remittance {amt_display} is exempt from the annual outward limit.",
            details={
                "direction": request.direction,
                "amount_inr": normalized.amount_inr,
                "amount_usd": normalized.amount_usd,
                "fx_rate_used": normalized.fx_rate_used,
                "usd_fx_rate_to_inr": normalized.usd_fx_rate_to_inr,
                "fx_table_date": normalized.fx_table_date,
                "annual_limit_usd": limit_usd,
            },
        )

    fy_to_date_usd = round_money(to_decimal(request.fy_to_date_usd))
    projected_usd = round_money(fy_to_date_usd + normalized.amount_usd)
    headroom_usd = round_money(limit_usd - projected_usd)
    details = {
        "amount_inr": normalized.amount_inr,
        "amount_usd": normalized.amount_usd,
        "fy_to_date_usd": fy_to_date_usd,
        "projected_total_usd": projected_usd,
        "annual_limit_usd": limit_usd,
        "headroom_after_usd": headroom_usd,
        "fx_rate_used": normalized.fx_rate_used,
        "usd_fx_rate_to_inr": normalized.usd_fx_rate_to_inr,
        "fx_table_date": normalized.fx_table_date,
    }
    if projected_usd > limit_usd:
        return CheckResult(
            rule_id="LIM-001",
            status="fail",
            summary=(
                f"Transfer {amt_display} brings projected FY outward total to "
                f"{format_money(projected_usd, 'USD')}, exceeding annual limit "
                f"{format_money(limit_usd, 'USD')}."
            ),
            details=details,
        )
    return CheckResult(
        rule_id="LIM-001",
        status="pass",
        summary=(
            f"Transfer {amt_display} is within annual outward limit "
            f"({format_money(projected_usd, 'USD')} of {format_money(limit_usd, 'USD')}; "
            f"{format_money(headroom_usd, 'USD')} headroom remaining)."
        ),
        details=details,
    )


def check_kyc_tier(
    request: RemittanceRequest,
    normalized: NormalizedAmounts,
    config: dict[str, Any],
) -> CheckResult:
    """KYC-001: Compare normalized INR transfer amount against the customer's INR tier cap."""
    tier_cfg = config.get("kyc_tier_limits_inr", {}).get(str(request.customer.kyc_tier))
    if tier_cfg is None:
        return CheckResult(
            rule_id="KYC-001",
            status="fail",
            summary=f"Unsupported KYC tier '{request.customer.kyc_tier}'.",
            details={
                "kyc_tier": request.customer.kyc_tier,
                "fx_rate_used": normalized.fx_rate_used,
                "fx_table_date": normalized.fx_table_date,
            },
        )

    tier_max_inr = round_money(to_decimal(tier_cfg["max_tx_inr"]))
    amt_display = format_inr_with_usd(normalized.amount_inr, normalized.amount_usd)
    details = {
        "kyc_tier": request.customer.kyc_tier,
        "amount_inr": normalized.amount_inr,
        "amount_usd": normalized.amount_usd,
        "tier_max_inr": tier_max_inr,
        "fx_rate_used": normalized.fx_rate_used,
        "fx_table_date": normalized.fx_table_date,
    }
    if normalized.amount_inr > tier_max_inr:
        return CheckResult(
            rule_id="KYC-001",
            status="fail",
            summary=(
                f"Amount {amt_display} exceeds KYC Tier {request.customer.kyc_tier} "
                f"cap {format_inr(tier_max_inr)}."
            ),
            details=details,
        )
    return CheckResult(
        rule_id="KYC-001",
        status="pass",
        summary=(
            f"Amount {amt_display} is within KYC Tier {request.customer.kyc_tier} "
            f"cap {format_inr(tier_max_inr)}."
        ),
        details=details,
    )


def check_purpose(request: RemittanceRequest, config: dict[str, Any]) -> CheckResult:
    """PUR-001: Validate purpose code status and check for missing required documents."""
    entry = config.get("purpose_catalogue", {}).get(request.purpose_code)
    if entry is None:
        return CheckResult(
            rule_id="PUR-001",
            status="fail",
            summary=f"Unknown purpose code '{request.purpose_code}'.",
            details={"purpose_code": request.purpose_code},
        )

    purpose_status = entry["status"]
    required_docs = [doc.strip().lower() for doc in entry.get("required_documents", [])]
    provided_docs = set(request.documents)
    missing_docs = [doc for doc in required_docs if doc not in provided_docs]
    details = {
        "purpose_code": request.purpose_code,
        "purpose_status": purpose_status,
        "required_documents": required_docs,
        "provided_documents": sorted(provided_docs),
        "missing_documents": missing_docs,
    }
    if purpose_status == "prohibited":
        return CheckResult(
            rule_id="PUR-001",
            status="fail",
            summary=f"Purpose code '{request.purpose_code}' is prohibited.",
            details=details,
        )
    if missing_docs:
        return CheckResult(
            rule_id="PUR-001",
            status="warn",
            summary=(
                f"Purpose '{request.purpose_code}' ({purpose_status}) is missing required "
                f"documents: {', '.join(missing_docs)}."
            ),
            details=details,
        )
    return CheckResult(
        rule_id="PUR-001",
        status="pass",
        summary=f"Purpose '{request.purpose_code}' ({purpose_status}) has all required documents.",
        details=details,
    )


def check_corridor_risk(request: RemittanceRequest, config: dict[str, Any]) -> CheckResult:
    """COR-001: Assess destination country corridor risk and required enhanced checks."""
    corridor_cfg = config.get("corridor_risk", {})
    countries = corridor_cfg.get("countries", {})
    country_code = request.beneficiary.country
    known_country = country_code in countries
    risk_tier = countries.get(country_code, corridor_cfg.get("default_risk", "medium"))
    enhanced_checks = corridor_cfg.get("tiers", {}).get(risk_tier, {}).get("enhanced_checks", [])
    details = {
        "country": country_code,
        "known_country": known_country,
        "corridor_risk": risk_tier,
        "is_new_beneficiary": request.beneficiary.is_new,
        "enhanced_checks": enhanced_checks,
    }
    if risk_tier == "low":
        return CheckResult(
            rule_id="COR-001",
            status="pass",
            summary=f"Destination country '{country_code}' is a low-risk corridor.",
            details=details,
        )
    origin_note = "known" if known_country else "unlisted (defaulted)"
    return CheckResult(
        rule_id="COR-001",
        status="warn",
        summary=(
            f"Destination country '{country_code}' ({origin_note}) is {risk_tier}-risk; "
            f"enhanced checks required: {', '.join(enhanced_checks) or 'manual review'}."
        ),
        details=details,
    )


def check_sanctions(
    request: RemittanceRequest,
    watchlist: list[WatchlistEntry],
    config: dict[str, Any],
) -> CheckResult:
    """SAN-001/SAN-002: Screen beneficiary name against the synthetic sanctions watchlist."""
    thresholds = config.get("sanctions_thresholds", {})
    reject_threshold = float(thresholds["reject_at_or_above"]["value"])
    review_threshold = float(thresholds["review_at_or_above"]["value"])
    match = screen_name(request.beneficiary.name, watchlist)
    matched = match.matched_entry
    details = {
        "query_name": match.query_name,
        "normalized_query": match.normalized_query,
        "best_score": match.best_score,
        "reject_threshold": reject_threshold,
        "review_threshold": review_threshold,
        "matched_entry_id": matched.entry_id if matched else None,
        "matched_name": matched.name if matched else None,
        "matched_program": matched.program if matched else None,
    }
    if match.best_score >= reject_threshold and matched is not None:
        return CheckResult(
            rule_id="SAN-001",
            status="fail",
            summary=(
                f"Sanctions match ({match.best_score:.1f} >= {reject_threshold:.0f}) "
                f"against {matched.entry_id} '{matched.name}'."
            ),
            details=details,
        )
    if match.best_score >= review_threshold and matched is not None:
        return CheckResult(
            rule_id="SAN-002",
            status="warn",
            summary=(
                f"Near-match sanctions hit ({match.best_score:.1f} between "
                f"{review_threshold:.0f} and {reject_threshold:.0f}) against "
                f"{matched.entry_id} '{matched.name}'."
            ),
            details=details,
        )
    return CheckResult(
        rule_id="SAN-001",
        status="pass",
        summary=(
            f"No sanctions match (highest score {match.best_score:.1f} < {review_threshold:.0f})."
        ),
        details=details,
    )
