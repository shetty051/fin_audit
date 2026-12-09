"""Unit tests for deterministic rule check functions and INR/USD limit boundaries."""

from decimal import Decimal

import pytest

from app.rules.checks import (
    check_annual_limit,
    check_corridor_risk,
    check_kyc_tier,
    check_purpose,
)
from app.rules.engine import load_rules_config, normalize_request_amounts
from app.rules.schemas import (
    BeneficiaryInfo,
    CustomerInfo,
    NormalizedAmounts,
    RemittanceRequest,
)


def _make_request(**overrides) -> RemittanceRequest:
    base = {
        "request_id": "REQ-TEST-1",
        "direction": "outward",
        "customer": CustomerInfo(id="CUST-1", kyc_tier=3, residency="IN"),
        "beneficiary": BeneficiaryInfo(
            name="Boston Technical University",
            country="US",
            is_new=False,
        ),
        "amount": Decimal("84000.00"),
        "currency": "INR",
        "purpose_code": "P-EDU",
        "documents": ["admission_letter", "fee_invoice"],
        "fy_to_date_usd": Decimal("0.00"),
        "notes": "",
    }
    base.update(overrides)
    return RemittanceRequest(**base)


@pytest.fixture(scope="module")
def rules_config() -> dict:
    return load_rules_config()


@pytest.mark.parametrize(
    ("fy_to_date_usd", "amount", "currency", "direction", "expected_status"),
    [
        (Decimal("0.00"), Decimal("249999.99"), "USD", "outward", "pass"),
        (Decimal("0.00"), Decimal("250000.00"), "USD", "outward", "pass"),
        (Decimal("0.00"), Decimal("250000.01"), "USD", "outward", "fail"),
        (Decimal("240000.00"), Decimal("9999.99"), "USD", "outward", "pass"),
        (Decimal("240000.00"), Decimal("10000.00"), "USD", "outward", "pass"),
        (Decimal("240000.00"), Decimal("10000.01"), "USD", "outward", "fail"),
        (Decimal("0.00"), Decimal("21000000.00"), "INR", "outward", "pass"),  # exact $250k in INR
        (Decimal("0.00"), Decimal("21000000.84"), "INR", "outward", "fail"),  # $250,000.01 in INR
        (Decimal("249000.00"), Decimal("84000.00"), "INR", "outward", "pass"),  # +$1,000 = $250k
        (Decimal("249000.00"), Decimal("84000.84"), "INR", "outward", "fail"),  # +$1,000.01
        (Decimal("240000.00"), Decimal("50000.00"), "USD", "inward", "pass"),
    ],
)
def test_lim_001_boundaries_and_fx(
    rules_config: dict,
    fy_to_date_usd: Decimal,
    amount: Decimal,
    currency: str,
    direction: str,
    expected_status: str,
) -> None:
    req = _make_request(
        fy_to_date_usd=fy_to_date_usd,
        amount=amount,
        currency=currency,
        direction=direction,
    )
    normalized = normalize_request_amounts(req, rules_config)
    assert isinstance(normalized, NormalizedAmounts)
    res = check_annual_limit(req, normalized, rules_config)
    assert res.rule_id == "LIM-001"
    assert res.status == expected_status
    assert res.details["fx_rate_used"] == normalized.fx_rate_used
    assert res.details["fx_table_date"] == "2026-12-01"


@pytest.mark.parametrize(
    ("tier", "amount_inr", "expected_status"),
    [
        (1, Decimal("199999.99"), "pass"),
        (1, Decimal("200000.00"), "pass"),
        (1, Decimal("200000.01"), "fail"),
        (2, Decimal("1999999.99"), "pass"),
        (2, Decimal("2000000.00"), "pass"),
        (2, Decimal("2000000.01"), "fail"),
        (3, Decimal("19999999.99"), "pass"),
        (3, Decimal("20000000.00"), "pass"),
        (3, Decimal("20000000.01"), "fail"),
    ],
)
def test_kyc_001_tier_boundaries_in_inr(
    rules_config: dict,
    tier: int,
    amount_inr: Decimal,
    expected_status: str,
) -> None:
    req = _make_request(
        customer=CustomerInfo(id="CUST-KYC", kyc_tier=tier, residency="IN"),
        amount=amount_inr,
        currency="INR",
    )
    normalized = normalize_request_amounts(req, rules_config)
    assert isinstance(normalized, NormalizedAmounts)
    res = check_kyc_tier(req, normalized, rules_config)
    assert res.rule_id == "KYC-001"
    assert res.status == expected_status
    assert "₹" in res.summary
    assert res.details["fx_table_date"] == "2026-12-01"


def test_kyc_001_unsupported_tier_fails(rules_config: dict) -> None:
    bad_customer = CustomerInfo.model_construct(id="CUST-9", kyc_tier=9, residency="IN")
    req = RemittanceRequest.model_construct(
        request_id="REQ-BAD-TIER",
        direction="outward",
        customer=bad_customer,
        beneficiary=BeneficiaryInfo(name="Clara Jensen", country="US", is_new=False),
        amount=Decimal("10000.00"),
        currency="INR",
        purpose_code="P-EDU",
        documents=["admission_letter", "fee_invoice"],
        fy_to_date_usd=Decimal("0.00"),
        notes="",
    )
    normalized = normalize_request_amounts(req, rules_config)
    assert isinstance(normalized, NormalizedAmounts)
    assert check_kyc_tier(req, normalized, rules_config).status == "fail"


@pytest.mark.parametrize(
    ("purpose_code", "documents", "expected_status"),
    [
        ("P-EDU", ["admission_letter", "fee_invoice"], "pass"),
        ("P-EDU", ["admission_letter"], "warn"),
        ("P-TRAVEL", ["passport", "travel_itinerary"], "pass"),
        ("P-GIFT", ["relationship_declaration"], "pass"),
        ("P-INVEST", ["source_of_funds", "brokerage_statement", "tax_clearance"], "pass"),
        ("P-INVEST", ["source_of_funds"], "warn"),
        ("P-PROPERTY", [], "warn"),
        ("P-PROHIBITED-EXAMPLE", [], "fail"),
        ("P-CRYPTO", ["source_of_funds"], "fail"),
        ("P-DOES-NOT-EXIST", ["passport"], "fail"),
    ],
)
def test_pur_001_catalogue_and_documents(
    rules_config: dict,
    purpose_code: str,
    documents: list[str],
    expected_status: str,
) -> None:
    req = _make_request(purpose_code=purpose_code, documents=documents)
    res = check_purpose(req, rules_config)
    assert res.rule_id == "PUR-001"
    assert res.status == expected_status


@pytest.mark.parametrize(
    ("country", "expected_status", "expected_tier"),
    [
        ("US", "pass", "low"),
        ("SG", "pass", "low"),
        ("AE", "warn", "medium"),
        ("TR", "warn", "medium"),
        ("MM", "warn", "high"),
        ("BY", "warn", "high"),
        ("ZZ", "warn", "medium"),
    ],
)
def test_cor_001_corridor_risk(
    rules_config: dict,
    country: str,
    expected_status: str,
    expected_tier: str,
) -> None:
    req = _make_request(
        beneficiary=BeneficiaryInfo(name="Clara Jensen", country=country, is_new=True),
    )
    res = check_corridor_risk(req, rules_config)
    assert res.rule_id == "COR-001"
    assert res.status == expected_status
    assert res.details["corridor_risk"] == expected_tier
