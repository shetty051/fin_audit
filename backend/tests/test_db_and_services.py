"""Integration tests for Phase 5 SQLite/Alembic, seeding, triage, audit(), and batch CSV."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from alembic.config import Config
from sqlalchemy import select

from alembic import command
from app.core.config import Settings
from app.db.models import Case, Customer, Transfer
from app.db.repository import get_customer_history
from app.db.seed import seed_database
from app.db.session import session_scope
from app.rules.schemas import BeneficiaryInfo, CustomerInfo, RemittanceRequest
from app.services.audit_service import audit
from app.services.batch import process_batch_csv
from app.services.triage import TriageOutcome, triage_request


def _temp_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_finaudit.db"
    return Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        gemini_api_key="",
        embedding_mode="offline",
        batch_max_rows=1000,
        batch_concurrency=4,
    )


def _upgrade_head(database_url: str) -> None:
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


def test_alembic_seed_and_db_fy_overrides_request_field(tmp_path: Path) -> None:
    settings = _temp_settings(tmp_path)
    _upgrade_head(settings.database_url)
    ref_now = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)

    with session_scope(settings.database_url) as session:
        summary = seed_database(session, now=ref_now)
        assert summary.customers == 20
        assert summary.transfers >= 290
        second = seed_database(session, now=ref_now)
        assert second.skipped_existing is True

        # SYN-CUST-015 has $242,000 USD approved outward; request claims fy_to_date_usd=0
        req = RemittanceRequest(
            request_id="T5-DB-FY-1",
            direction="outward",
            customer=CustomerInfo(id="SYN-CUST-015", kyc_tier=3, residency="IN"),
            beneficiary=BeneficiaryInfo(name="Clara Jensen", country="DE", is_new=False),
            amount=Decimal("1000000.00"),
            currency="INR",
            purpose_code="P-GIFT",
            documents=["pan_card", "relationship_declaration"],
            fy_to_date_usd=Decimal("0.00"),
        )
        res = audit(req, session=session, settings=settings, as_of=ref_now)
        assert res.verdict == "REJECTED"
        assert res.tier == "TIER_0"
        assert "LIM-001" in res.rule_ids
        assert res.llm_calls == 0

        saved = session.scalar(select(Case).where(Case.request_id == "T5-DB-FY-1"))
        assert saved is not None and saved.verdict == "REJECTED" and saved.tier == "TIER_0"

        hist = get_customer_history(session, "SYN-CUST-016", as_of=ref_now)
        assert len(hist.recent_transfers) == 6


def test_triage_tier_0_cites_rules_and_tier_1_escalates(tmp_path: Path) -> None:
    settings = _temp_settings(tmp_path)
    clean_req = RemittanceRequest(
        request_id="T5-CLEAN",
        direction="outward",
        customer=CustomerInfo(id="C-NEW", kyc_tier=3, residency="IN"),
        beneficiary=BeneficiaryInfo(name="Boston Technical University", country="US", is_new=False),
        amount=Decimal("250000.00"),
        currency="INR",
        purpose_code="P-EDU",
        documents=["admission_letter", "fee_invoice", "kyc_pan"],
    )
    out0 = triage_request(clean_req, settings=settings)
    assert isinstance(out0, TriageOutcome)
    assert out0.tier == "TIER_0" and out0.verdict == "APPROVED" and out0.llm_calls == 0
    assert out0.explanation_source == "template"
    assert any(r.rule_id for r in out0.explanation.reasons)

    # Missing docs -> NEEDS_REVIEW -> Tier 1 (degrades cleanly without key)
    review_req = RemittanceRequest(
        request_id="T5-REV",
        direction="outward",
        customer=CustomerInfo(id="C-NEW", kyc_tier=3, residency="IN"),
        beneficiary=BeneficiaryInfo(name="Boston Technical University", country="US", is_new=False),
        amount=Decimal("250000.00"),
        currency="INR",
        purpose_code="P-EDU",
        documents=["admission_letter"],
    )
    out1 = triage_request(review_req, settings=settings)
    assert isinstance(out1, TriageOutcome)
    assert out1.tier == "TIER_1" and out1.verdict == "NEEDS_REVIEW"
    assert any(r.rule_id == "PUR-001" for r in out1.explanation.reasons)


def test_batch_csv_persists_cases_and_enforces_row_limit(tmp_path: Path) -> None:
    settings = _temp_settings(tmp_path)
    _upgrade_head(settings.database_url)
    with session_scope(settings.database_url) as session:
        seed_database(session)

    sample_csv = Path(__file__).resolve().parents[1] / "data" / "samples" / "batch_sample.csv"
    summary = process_batch_csv(sample_csv, settings=settings)
    assert summary.total_rows == 15
    assert summary.errors == 0
    assert summary.counts_by_verdict == {"APPROVED": 5, "NEEDS_REVIEW": 7, "REJECTED": 3}
    assert summary.counts_by_tier["TIER_0"] == 8
    assert summary.counts_by_tier["TIER_1"] == 7
    assert summary.llm_calls_saved == 15

    with session_scope(settings.database_url) as session:
        case_count = len(session.scalars(select(Case)).all())
        cust_count = len(session.scalars(select(Customer)).all())
        tx_count = len(session.scalars(select(Transfer)).all())
        assert case_count == 15 and cust_count == 20 and tx_count >= 298

    # Over batch_max_rows limit raises ValueError
    small_limit_settings = settings.model_copy(update={"batch_max_rows": 5})
    try:
        process_batch_csv(sample_csv, settings=small_limit_settings)
        raise AssertionError("Expected ValueError for exceeding batch_max_rows")
    except ValueError as exc:
        assert "exceeding maximum limit of 5" in str(exc)
