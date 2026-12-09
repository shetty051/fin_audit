"""Tests for Decimal money math, INR formatting, FX normalization, and currency parity."""

import json
from decimal import Decimal

import pytest

from app.rules.engine import evaluate, load_rules_config, normalize_request_amounts, safe_evaluate
from app.rules.money import format_inr, format_inr_with_usd, format_money, round_money
from app.rules.schemas import (
    BeneficiaryInfo,
    CustomerInfo,
    Decision,
    InputErrorResponse,
    RemittanceRequest,
)


def _req(amount: Decimal, currency: str, **overrides) -> RemittanceRequest:
    base = {
        "request_id": "REQ-FX-1",
        "direction": "outward",
        "customer": CustomerInfo(id="CUST-1", kyc_tier=3, residency="IN"),
        "beneficiary": BeneficiaryInfo(
            name="Boston Technical University",
            country="US",
            is_new=False,
        ),
        "amount": amount,
        "currency": currency,
        "purpose_code": "P-EDU",
        "documents": ["admission_letter", "fee_invoice"],
        "fy_to_date_usd": Decimal("0.00"),
        "notes": "",
    }
    base.update(overrides)
    return RemittanceRequest(**base)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Decimal("0"), "₹0.00"),
        (Decimal("999.5"), "₹999.50"),
        (Decimal("1000"), "₹1,000.00"),
        (Decimal("200000"), "₹2,00,000.00"),
        (Decimal("1025000"), "₹10,25,000.00"),
        (Decimal("1200000"), "₹12,00,000.00"),
        (Decimal("20000000"), "₹2,00,00,000.00"),
        (Decimal("-125000.4"), "-₹1,25,000.40"),
    ],
)
def test_format_inr_indian_grouping(amount: Decimal, expected: str) -> None:
    assert format_inr(amount) == expected


@pytest.mark.parametrize(
    ("amount", "currency", "expected"),
    [
        (Decimal("1200000"), "INR", "₹12,00,000.00"),
        (Decimal("12300"), "USD", "USD 12,300.00"),
        (Decimal("9500.5"), "EUR", "EUR 9,500.50"),
    ],
)
def test_format_money_dispatch(amount: Decimal, currency: str, expected: str) -> None:
    assert format_money(amount, currency) == expected


def test_format_inr_with_usd_contains_expected_phrase() -> None:
    text = format_inr_with_usd(Decimal("1025000.00"), Decimal("12300.00"))
    assert text == "₹10,25,000.00 (about USD 12,300.00 at the dated rate)"


def test_round_money_uses_half_up_not_half_even() -> None:
    # 42.42 / 84.00 = 0.505 -> ROUND_HALF_UP yields 0.51 (banker's rounding would yield 0.50)
    assert round_money(Decimal("42.42") / Decimal("84.00")) == Decimal("0.51")
    cfg = load_rules_config()
    decision = evaluate(_req(Decimal("42.42"), "INR"), config=cfg)
    assert isinstance(decision, Decision)
    assert decision.amount_usd == Decimal("0.51")


def test_same_transfer_in_inr_or_usd_yields_same_verdict() -> None:
    inr_decision = evaluate(
        _req(
            Decimal("1008000.00"),
            "INR",
            customer=CustomerInfo(id="CUST-1", kyc_tier=2, residency="IN"),
            fy_to_date_usd=Decimal("18000.00"),
        )
    )
    usd_decision = evaluate(
        _req(
            Decimal("12000.00"),
            "USD",
            customer=CustomerInfo(id="CUST-1", kyc_tier=2, residency="IN"),
            fy_to_date_usd=Decimal("18000.00"),
        )
    )
    assert isinstance(inr_decision, Decision)
    assert isinstance(usd_decision, Decision)
    assert inr_decision.verdict == usd_decision.verdict == "APPROVED"
    assert inr_decision.risk_score == usd_decision.risk_score
    assert inr_decision.amount_inr == usd_decision.amount_inr == Decimal("1008000.00")
    assert inr_decision.amount_usd == usd_decision.amount_usd == Decimal("12000.00")


def test_usd_limit_boundary_expressed_in_inr() -> None:
    # With FY-to-date USD 200,000.00, remaining USD headroom is USD 50,000.00 = ₹42,00,000.00
    at_limit = evaluate(
        _req(
            Decimal("4200000.00"),
            "INR",
            fy_to_date_usd=Decimal("200000.00"),
        )
    )
    above_limit = evaluate(
        _req(
            Decimal("4200000.84"),
            "INR",
            fy_to_date_usd=Decimal("200000.00"),
        )
    )
    assert isinstance(at_limit, Decision)
    assert isinstance(above_limit, Decision)
    assert at_limit.verdict == "APPROVED"
    assert above_limit.verdict == "REJECTED"


@pytest.mark.parametrize("bad_currency", ["XYZ", "JPY", "BTC"])
def test_unsupported_currency_returns_structured_error(bad_currency: str) -> None:
    result = evaluate(_req(Decimal("1000.00"), bad_currency))
    assert isinstance(result, InputErrorResponse)
    assert result.status == "error"
    assert result.error_code == "UNSUPPORTED_CURRENCY"

    raw = safe_evaluate(
        {
            "request_id": "REQ-BAD-CCY",
            "direction": "outward",
            "customer": {"id": "C1", "kyc_tier": 2, "residency": "IN"},
            "beneficiary": {"name": "Clara Jensen", "country": "US", "is_new": False},
            "amount": "1000.00",
            "currency": bad_currency,
            "purpose_code": "P-EDU",
        }
    )
    assert isinstance(raw, InputErrorResponse)
    assert raw.error_code == "UNSUPPORTED_CURRENCY"


def test_json_serialization_emits_money_as_strings_and_records_fx_metadata() -> None:
    decision = evaluate(_req(Decimal("1000.00"), "EUR"))
    assert isinstance(decision, Decision)
    payload = json.loads(decision.model_dump_json())

    assert payload["amount_inr"] == "90000.00"
    assert payload["amount_usd"] == "1071.43"
    assert payload["fx_rate_used"] == "90.00"
    assert payload["fx_table_date"] == "2026-12-01"
    assert isinstance(payload["amount_inr"], str)
    assert isinstance(payload["amount_usd"], str)

    lim_details = payload["results"][0]["details"]
    assert lim_details["amount_inr"] == "90000.00"
    assert lim_details["fx_rate_used"] == "90.00"
    assert lim_details["fx_table_date"] == "2026-12-01"

    cfg = load_rules_config()
    norm = normalize_request_amounts(_req(Decimal("1000.00"), "EUR"), cfg)
    assert not isinstance(norm, InputErrorResponse)
    assert norm.amount_inr == Decimal("90000.00")
