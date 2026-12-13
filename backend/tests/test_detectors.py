"""Unit tests for Phase 5 behavioural compliance detectors."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.rules.engine import load_rules_config, normalize_request_amounts
from app.rules.schemas import (
    BeneficiaryInfo,
    CustomerHistory,
    CustomerInfo,
    HistoricalTransfer,
    NormalizedAmounts,
    RemittanceRequest,
)
from app.services.detectors import (
    check_corridor_change,
    check_new_beneficiary_high_value,
    check_round_tripping,
    check_structuring,
    check_velocity,
)

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)


def _req(
    *,
    direction: str = "outward",
    amount: str = "100000.00",
    country: str = "US",
    ben_name: str = "Boston Technical University",
    is_new: bool = False,
) -> RemittanceRequest:
    return RemittanceRequest(
        request_id="DET-TEST-1",
        direction=direction,  # type: ignore[arg-type]
        customer=CustomerInfo(id="CUST-DET", kyc_tier=3, residency="IN"),
        beneficiary=BeneficiaryInfo(name=ben_name, country=country, is_new=is_new),
        amount=Decimal(amount),
        currency="INR",
        purpose_code="P-GIFT",
        documents=["pan_card", "relationship_declaration"],
    )


def _norm(req: RemittanceRequest, cfg: dict) -> NormalizedAmounts:
    res = normalize_request_amounts(req, cfg)
    assert isinstance(res, NormalizedAmounts)
    return res


def _tx(
    idx: int,
    *,
    hours_ago: int = 1,
    days_ago: int = 0,
    direction: str = "outward",
    amount_inr: str = "100000.00",
    country: str = "US",
    ben_name: str = "Boston Technical University",
    status: str = "APPROVED",
) -> HistoricalTransfer:
    ts = NOW - timedelta(days=days_ago, hours=hours_ago)
    return HistoricalTransfer(
        request_id=f"H-{idx}",
        direction=direction,  # type: ignore[arg-type]
        amount_inr=Decimal(amount_inr),
        amount_usd=Decimal("1190.48"),
        beneficiary_name=ben_name,
        beneficiary_country=country,
        status=status,
        created_at=ts,
    )


def test_vel_001_boundary_and_inward_exemption() -> None:
    cfg = load_rules_config()
    req = _req(amount="50000.00")
    norm = _norm(req, cfg)

    at_cap = CustomerHistory(
        recent_transfers=tuple(_tx(i, hours_ago=i + 1) for i in range(4)),
        as_of=NOW,
    )
    assert check_velocity(req, norm, at_cap, cfg).status == "pass"

    over_cap = CustomerHistory(
        recent_transfers=tuple(_tx(i, hours_ago=i + 1) for i in range(5)),
        as_of=NOW,
    )
    res = check_velocity(req, norm, over_cap, cfg)
    assert res.status == "warn"
    assert res.rule_id == "VEL-001"

    inward_req = _req(direction="inward", amount="50000.00")
    assert check_velocity(inward_req, norm, over_cap, cfg).status == "pass"


def test_str_001_structuring_window_and_threshold() -> None:
    cfg = load_rules_config()
    req = _req(amount="300000.00")
    norm = _norm(req, cfg)

    # 2 prior 300k + 1 current 300k = 900k >= 850k across 3 tx -> warn
    hist = CustomerHistory(
        recent_transfers=(
            _tx(1, days_ago=1, amount_inr="300000.00"),
            _tx(2, days_ago=2, amount_inr="300000.00"),
        ),
        as_of=NOW,
    )
    res = check_structuring(req, norm, hist, cfg)
    assert res.status == "warn"
    assert res.rule_id == "STR-001"

    # Below cumulative 850k (250k x 3 = 750k) -> pass
    low_req = _req(amount="250000.00")
    low_norm = _norm(low_req, cfg)
    low_hist = CustomerHistory(
        recent_transfers=(
            _tx(1, days_ago=1, amount_inr="250000.00"),
            _tx(2, days_ago=2, amount_inr="250000.00"),
        ),
        as_of=NOW,
    )
    assert check_structuring(low_req, low_norm, low_hist, cfg).status == "pass"


def test_ben_001_new_beneficiary_high_value() -> None:
    cfg = load_rules_config()
    req_high_new = _req(amount="2500000.00", ben_name="Brand New Overseas Co", is_new=True)
    norm_high = _norm(req_high_new, cfg)
    res = check_new_beneficiary_high_value(req_high_new, norm_high, CustomerHistory(as_of=NOW), cfg)
    assert res.status == "warn"

    hist_known = CustomerHistory(
        known_beneficiaries=frozenset({"boston technical university"}),
        as_of=NOW,
    )
    req_known = _req(amount="2500000.00", ben_name="Boston Technical University", is_new=False)
    assert check_new_beneficiary_high_value(req_known, norm_high, hist_known, cfg).status == "pass"

    req_spoof = _req(amount="2500000.00", ben_name="Unseen Counterparty LLC", is_new=False)
    assert check_new_beneficiary_high_value(req_spoof, norm_high, hist_known, cfg).status == "warn"


def test_rnd_001_round_tripping_window_and_tolerance() -> None:
    cfg = load_rules_config()
    req = _req(direction="outward", amount="415000.00")
    norm = _norm(req, cfg)

    hist_hit = CustomerHistory(
        recent_transfers=(_tx(1, days_ago=3, direction="inward", amount_inr="420000.00"),),
        as_of=NOW,
    )
    assert check_round_tripping(req, norm, hist_hit, cfg).status == "warn"

    hist_old = CustomerHistory(
        recent_transfers=(_tx(1, days_ago=20, direction="inward", amount_inr="420000.00"),),
        as_of=NOW,
    )
    assert check_round_tripping(req, norm, hist_old, cfg).status == "pass"


def test_cor_002_sudden_corridor_change() -> None:
    cfg = load_rules_config()
    hist = CustomerHistory(
        recent_transfers=tuple(_tx(i, days_ago=i + 1, country="US") for i in range(4)),
        prior_countries=frozenset({"US"}),
        as_of=NOW,
    )
    req_de = _req(country="DE", ben_name="Elena Weber", is_new=False)
    norm = _norm(req_de, cfg)
    assert check_corridor_change(req_de, norm, hist, cfg).status == "warn"

    req_us = _req(country="US", is_new=False)
    assert check_corridor_change(req_us, norm, hist, cfg).status == "pass"
