"""Deterministic compliance rules engine, FX normalizer, and verdict aggregator.

This module loads versioned rules configuration using `Decimal` precision,
normalizes each request to INR (and USD for `LIM-001`) before running checks,
aggregates a deterministic verdict (`APPROVED`, `NEEDS_REVIEW`, or `REJECTED`),
and returns structured errors for unsupported currencies or malformed inputs.
"""

import json
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.config import get_settings
from app.rules.checks import (
    check_annual_limit,
    check_corridor_risk,
    check_kyc_tier,
    check_purpose,
    check_sanctions,
)
from app.rules.money import format_inr_with_usd, round_money, to_decimal
from app.rules.sanctions import WatchlistEntry, load_watchlist
from app.rules.schemas import (
    CheckResult,
    CustomerHistory,
    Decision,
    InputErrorResponse,
    NormalizedAmounts,
    RemittanceRequest,
)
from app.services.detectors import run_behavioural_detectors


def load_rules_config(config_path: Path | None = None) -> dict[str, Any]:
    """Read and parse the versioned JSON rules configuration using Decimal numbers."""
    resolved_path = config_path or get_settings().thresholds_file_path
    return json.loads(resolved_path.read_text(encoding="utf-8"), parse_float=Decimal)


def normalize_request_amounts(
    request: RemittanceRequest,
    config: dict[str, Any],
) -> NormalizedAmounts | InputErrorResponse:
    """Normalize transfer amount to INR and USD before running compliance checks."""
    fx_table = config.get("fx_table", {})
    fx_table_date = str(fx_table.get("fx_table_date", ""))
    rates = fx_table.get("rates_to_inr", {})
    currency = request.currency.upper()

    if currency not in rates or "USD" not in rates:
        return InputErrorResponse(
            error_code="UNSUPPORTED_CURRENCY",
            message=f"Unsupported currency '{currency}' for FX table dated {fx_table_date}.",
            errors=[
                {
                    "loc": "currency",
                    "currency": currency,
                    "supported_currencies": sorted(rates.keys()),
                }
            ],
        )

    fx_rate_used = to_decimal(rates[currency]["rate"])
    usd_rate_to_inr = to_decimal(rates["USD"]["rate"])
    raw_amount = to_decimal(request.amount)

    amount_inr = round_money(raw_amount * fx_rate_used)
    if currency == "USD":
        amount_usd = round_money(raw_amount)
    else:
        amount_usd = round_money(amount_inr / usd_rate_to_inr)

    return NormalizedAmounts(
        amount_inr=amount_inr,
        amount_usd=amount_usd,
        fx_rate_used=fx_rate_used,
        usd_fx_rate_to_inr=usd_rate_to_inr,
        fx_table_date=fx_table_date,
    )


def _compute_risk_score(results: list[CheckResult], config: dict[str, Any]) -> int:
    """Sum configured per-rule risk weights and cap the total at 100."""
    weights = config.get("risk_weights", {})
    total = 0
    for result in results:
        rule_weights = weights.get(result.rule_id, {})
        if (
            result.rule_id == "COR-001"
            and result.status == "warn"
            and result.details.get("corridor_risk") == "high"
        ):
            total += int(rule_weights.get("warn_high", rule_weights.get("warn", 0)))
        else:
            total += int(rule_weights.get(result.status, 0))
    return min(100, max(0, total))


def _aggregate_verdict(results: list[CheckResult]) -> str:
    """Determine final verdict: any fail -> REJECTED, any warn -> NEEDS_REVIEW, else APPROVED."""
    statuses = {result.status for result in results}
    if "fail" in statuses:
        return "REJECTED"
    if "warn" in statuses:
        return "NEEDS_REVIEW"
    return "APPROVED"


def _build_reasons(results: list[CheckResult], normalized: NormalizedAmounts) -> list[str]:
    """Build human-readable decision reasons with rule IDs and formatted INR/USD amounts."""
    amt_display = format_inr_with_usd(normalized.amount_inr, normalized.amount_usd)
    flagged: list[str] = []
    for result in results:
        if result.status == "pass":
            continue
        if result.rule_id in {"LIM-001", "KYC-001"}:
            flagged.append(f"[{result.rule_id}] {result.summary}")
        else:
            flagged.append(f"[{result.rule_id}] {result.summary} [Transfer: {amt_display}]")
    if flagged:
        return flagged
    rule_ids = ", ".join(r.rule_id for r in results)
    return [f"[{rule_ids}] Transfer {amt_display} passed all deterministic compliance checks."]


def evaluate(
    request: RemittanceRequest,
    *,
    history: CustomerHistory | None = None,
    config: dict[str, Any] | None = None,
    watchlist: list[WatchlistEntry] | None = None,
) -> Decision | InputErrorResponse:
    """Normalize currency amounts, run all compliance checks, and return a Decision."""
    loaded_config = config if config is not None else load_rules_config()
    normalized = normalize_request_amounts(request, loaded_config)
    if isinstance(normalized, InputErrorResponse):
        return normalized

    effective_history = history or CustomerHistory(
        fy_to_date_usd=to_decimal(request.fy_to_date_usd)
    )
    effective_request = request.model_copy(
        update={"fy_to_date_usd": effective_history.fy_to_date_usd}
    )

    loaded_watchlist = watchlist if watchlist is not None else load_watchlist()
    results = [
        check_annual_limit(effective_request, normalized, loaded_config),
        check_kyc_tier(effective_request, normalized, loaded_config),
        check_purpose(effective_request, loaded_config),
        check_corridor_risk(effective_request, loaded_config),
        check_sanctions(effective_request, loaded_watchlist, loaded_config),
        *run_behavioural_detectors(
            effective_request, normalized, effective_history, loaded_config
        ),
    ]

    return Decision(
        verdict=_aggregate_verdict(results),
        risk_score=_compute_risk_score(results, loaded_config),
        amount_inr=normalized.amount_inr,
        amount_usd=normalized.amount_usd,
        fx_rate_used=normalized.fx_rate_used,
        fx_table_date=normalized.fx_table_date,
        results=results,
        reasons=_build_reasons(results, normalized),
        config_version=str(loaded_config["config_version"]),
    )


def safe_evaluate(
    raw_input: str | bytes | Mapping[str, Any],
    *,
    history: CustomerHistory | None = None,
    config: dict[str, Any] | None = None,
    watchlist: list[WatchlistEntry] | None = None,
) -> Decision | InputErrorResponse:
    """Parse raw JSON or mapping input with Decimal precision without raising exceptions."""
    try:
        if isinstance(raw_input, (str, bytes)):
            parsed = json.loads(raw_input, parse_float=Decimal)
        elif isinstance(raw_input, Mapping):
            parsed = dict(raw_input)
        else:
            return InputErrorResponse(
                error_code="INVALID_INPUT_TYPE",
                message=f"Expected JSON string or mapping, got {type(raw_input).__name__}.",
            )
    except json.JSONDecodeError as exc:
        return InputErrorResponse(
            error_code="MALFORMED_JSON",
            message=f"Malformed JSON input at line {exc.lineno}, column {exc.colno}.",
            errors=[{"msg": exc.msg, "lineno": exc.lineno, "colno": exc.colno}],
        )

    if not isinstance(parsed, Mapping):
        return InputErrorResponse(
            error_code="INVALID_JSON_ROOT",
            message="Top-level JSON value must be an object.",
        )

    try:
        request = RemittanceRequest.model_validate(parsed)
    except ValidationError as exc:
        formatted_errors = [
            {
                "loc": ".".join(str(part) for part in err["loc"]),
                "msg": err["msg"],
                "type": err["type"],
            }
            for err in exc.errors()
        ]
        return InputErrorResponse(
            error_code="VALIDATION_ERROR",
            message="Remittance request failed schema validation.",
            errors=formatted_errors,
        )

    return evaluate(request, history=history, config=config, watchlist=watchlist)
