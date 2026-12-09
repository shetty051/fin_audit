"""Unit tests for name normalization, synthetic watchlist loading, and RapidFuzz screening."""

from decimal import Decimal

import pytest

from app.rules.checks import check_sanctions
from app.rules.engine import load_rules_config
from app.rules.sanctions import WatchlistEntry, load_watchlist, normalize_name
from app.rules.schemas import BeneficiaryInfo, CustomerInfo, RemittanceRequest


@pytest.fixture(scope="module")
def watchlist() -> list[WatchlistEntry]:
    return load_watchlist()


@pytest.fixture(scope="module")
def rules_config() -> dict:
    return load_rules_config()


def _req_for_beneficiary(name: str) -> RemittanceRequest:
    return RemittanceRequest(
        request_id="REQ-SAN-1",
        direction="outward",
        customer=CustomerInfo(id="CUST-1", kyc_tier=3, residency="IN"),
        beneficiary=BeneficiaryInfo(name=name, country="US", is_new=True),
        amount=Decimal("84000.00"),
        currency="INR",
        purpose_code="P-GIFT",
        documents=["relationship_declaration"],
        fy_to_date_usd=Decimal("0.00"),
        notes="",
    )


@pytest.mark.parametrize(
    ("raw_name", "expected_normalized"),
    [
        ("Al-Noor Trading LLC", "al noor trading"),
        ("AL NOOR TRADING PVT. LTD.", "al noor trading"),
        ("Trading Al-Noor Inc", "al noor trading"),
        ("José María Mendoza", "jose maria mendoza"),
        ("François-Xavier Beaumont", "beaumont francois xavier"),
        ("Müller & Söhne Export AG", "export muller sohne"),
        ("   ", ""),
    ],
)
def test_normalize_name_rules(raw_name: str, expected_normalized: str) -> None:
    assert normalize_name(raw_name) == expected_normalized


def test_watchlist_contains_expected_synthetic_rows(watchlist: list[WatchlistEntry]) -> None:
    assert len(watchlist) >= 55


@pytest.mark.parametrize(
    ("beneficiary_name", "expected_rule_id", "expected_status"),
    [
        ("Al-Noor Trading LLC", "SAN-001", "fail"),
        ("Al Noor Trading Pvt Ltd", "SAN-001", "fail"),
        ("Mendoza Jose Maria", "SAN-001", "fail"),
        ("Victor Petrovich Sokoloff", "SAN-001", "fail"),
        ("Al Noor Trding Co", "SAN-001", "fail"),
        ("Al Noor Traders", "SAN-002", "warn"),
        ("Vanguard Shadow Corp", "SAN-002", "warn"),
        ("Tariq Mansoor", "SAN-002", "warn"),
        ("Tariq Al-Mansur", "SAN-001", "fail"),
        ("Boston Technical University", "SAN-001", "pass"),
        ("Aarav Mehta", "SAN-001", "pass"),
        ("Nordic Care Clinic", "SAN-001", "pass"),
    ],
)
def test_sanctions_screening_variants(
    watchlist: list[WatchlistEntry],
    rules_config: dict,
    beneficiary_name: str,
    expected_rule_id: str,
    expected_status: str,
) -> None:
    res = check_sanctions(_req_for_beneficiary(beneficiary_name), watchlist, rules_config)
    assert res.rule_id == expected_rule_id
    assert res.status == expected_status


@pytest.mark.parametrize(
    ("query_name", "target_name", "expected_status"),
    [
        ("ABCDEFGHIJ", "ABCDEFGHKL", "warn"),
        ("ABCDEFGHIJ", "ABCDEFGHIJ", "fail"),
        ("ABCDEFGHIJ", "ABCDE12345", "pass"),
    ],
)
def test_sanctions_threshold_bands(
    rules_config: dict,
    query_name: str,
    target_name: str,
    expected_status: str,
) -> None:
    mini_watchlist = [
        WatchlistEntry(
            entry_id="TEST-1",
            name=target_name,
            normalized_name=normalize_name(target_name),
            entity_type="entity",
            program="SYNTHETIC-TEST",
            country="US",
        )
    ]
    res = check_sanctions(_req_for_beneficiary(query_name), mini_watchlist, rules_config)
    assert res.status == expected_status
