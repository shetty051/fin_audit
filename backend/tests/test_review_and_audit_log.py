"""Tests for Phase 6 human review, hash-chained audit log, tamper detection, and PDF export."""

import re
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import text

from alembic import command
from app.core.config import Settings
from app.db.models import Case
from app.db.seed import seed_database
from app.db.session import session_scope
from app.rules.schemas import BeneficiaryInfo, CustomerInfo, RemittanceRequest
from app.services.audit_log import (
    append_audit_event,
    record_config_version_if_changed,
    verify_chain,
)
from app.services.audit_service import AuditResult, audit
from app.services.batch import process_batch_csv
from app.services.pdf_export import generate_case_pdf
from app.services.review import review_case


def _init_db(tmp_path: Path) -> tuple[Settings, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "phase6_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    settings = Settings(database_url=db_url, gemini_api_key="", embedding_mode="offline")
    return settings, db_file


def _make_req(
    req_id: str, *, country: str = "US", amount: str = "200000.00"
) -> RemittanceRequest:
    docs = (
        ["admission_letter", "fee_invoice"]
        if country == "US"
        else ["relationship_declaration"]
    )
    return RemittanceRequest(
        request_id=req_id,
        direction="outward",
        customer=CustomerInfo(id="P6-CUST-1", kyc_tier=3, residency="IN"),
        beneficiary=BeneficiaryInfo(
            name="Boston Technical University", country=country, is_new=False
        ),
        amount=Decimal(amount),
        currency="INR",
        purpose_code="P-EDU" if country == "US" else "P-GIFT",
        documents=docs,
    )


def test_review_workflow_approve_reject_request_info_and_validation(tmp_path: Path) -> None:
    settings, _ = _init_db(tmp_path)
    with session_scope(settings.database_url) as session:
        res1 = audit(_make_req("P6-REV-1", country="AE"), session=session, settings=settings)
        assert isinstance(res1, AuditResult)
        assert res1.verdict == "NEEDS_REVIEW"
        assert res1.status == "pending_review"

        with pytest.raises(ValueError, match="Reviewer name is required"):
            review_case(session, "P6-REV-1", action="approve", reviewer="  ", reason="OK")
        with pytest.raises(ValueError, match="Written reason is required"):
            review_case(session, "P6-REV-1", action="reject", reviewer="alice", reason="")

        info_res = review_case(
            session,
            "P6-REV-1",
            action="request_info",
            reviewer="alice",
            reason="Need bank statement",
        )
        assert info_res.status == "info_requested"
        assert info_res.final_decision == "info_requested"

        app_res = review_case(
            session, "P6-REV-1", action="approve", reviewer="bob", reason="Source verified"
        )
        assert app_res.status == "approved"
        assert app_res.final_decision == "approved"
        assert app_res.reviewer == "bob"

        row = session.get(Case, res1.case_id)
        assert row is not None and row.reviewer == "bob"
        assert row.review_reason == "Source verified" and row.reviewed_at is not None

        with pytest.raises(ValueError, match="cannot be reviewed"):
            review_case(session, "P6-REV-1", action="reject", reviewer="bob", reason="Too late")

        res2 = audit(_make_req("P6-REV-2", country="AE"), session=session, settings=settings)
        assert isinstance(res2, AuditResult)
        rej = review_case(
            session, res2.case_id, action="reject", reviewer="carol", reason="High risk"
        )
        assert rej.status == "rejected" and rej.final_decision == "rejected"
        assert verify_chain(session).valid is True


def test_audit_log_triggers_block_update_and_delete(tmp_path: Path) -> None:
    settings, db_file = _init_db(tmp_path)
    with session_scope(settings.database_url) as session:
        audit(_make_req("P6-TRIG-1"), session=session, settings=settings)
        assert verify_chain(session).checked_entries >= 4

    conn = sqlite3.connect(db_file)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="UPDATE is forbidden"):
            conn.execute("UPDATE audit_log SET actor = 'mallory' WHERE id = 1;")
        with pytest.raises(sqlite3.DatabaseError, match="DELETE is forbidden"):
            conn.execute("DELETE FROM audit_log WHERE id = 1;")
    finally:
        conn.close()


def test_chain_valid_after_n_inserts_and_config_change(tmp_path: Path) -> None:
    settings, _ = _init_db(tmp_path)
    with session_scope(settings.database_url) as session:
        seed_database(session, now=datetime(2026, 6, 15, 12, 0, tzinfo=UTC))

    sample_csv = Path(__file__).resolve().parents[1] / "data" / "samples" / "batch_sample.csv"
    summary = process_batch_csv(sample_csv, settings=settings)
    assert summary.processed == 15

    with session_scope(settings.database_url) as session:
        assert record_config_version_if_changed(session, config_version="rules_v2", actor="admin")
        chain = verify_chain(session)
        assert chain.valid is True
        assert chain.checked_entries >= 47  # 15 * 3 + 2 config version events


def test_tamper_detection_edited_deleted_and_reordered_rows(tmp_path: Path) -> None:
    # 1. Edited payload detection
    s1, db1 = _init_db(tmp_path / "edit")
    with session_scope(s1.database_url) as session:
        for i in range(5):
            append_audit_event(session, event_type="AUDIT_RUN", payload={"idx": i}, actor="sys")
    conn = sqlite3.connect(db1)
    conn.execute("DROP TRIGGER IF EXISTS prevent_audit_log_update;")
    conn.execute("UPDATE audit_log SET payload_json = '{\"idx\":999}' WHERE id = 3;")
    conn.commit()
    conn.close()
    with session_scope(s1.database_url) as session:
        res = verify_chain(session)
        assert not res.valid and res.first_broken_id == 3
        assert "payload_hash mismatch" in (res.reason or "")

    # 2. Deleted row detection
    s2, db2 = _init_db(tmp_path / "delete")
    with session_scope(s2.database_url) as session:
        for i in range(4):
            append_audit_event(session, event_type="AUDIT_RUN", payload={"idx": i}, actor="sys")
    conn = sqlite3.connect(db2)
    conn.execute("DROP TRIGGER IF EXISTS prevent_audit_log_delete;")
    conn.execute("DELETE FROM audit_log WHERE id = 2;")
    conn.commit()
    conn.close()
    with session_scope(s2.database_url) as session:
        res = verify_chain(session)
        assert not res.valid and res.first_broken_id == 3
        assert "prev_hash mismatch" in (res.reason or "")

    # 3. Reordered rows detection (swap ids 2 and 3)
    s3, db3 = _init_db(tmp_path / "reorder")
    with session_scope(s3.database_url) as session:
        for i in range(4):
            append_audit_event(session, event_type="AUDIT_RUN", payload={"idx": i}, actor="sys")
    conn = sqlite3.connect(db3)
    conn.execute("DROP TRIGGER IF EXISTS prevent_audit_log_update;")
    conn.execute("UPDATE audit_log SET id = 999 WHERE id = 2;")
    conn.execute("UPDATE audit_log SET id = 2 WHERE id = 3;")
    conn.execute("UPDATE audit_log SET id = 3 WHERE id = 999;")
    conn.commit()
    conn.close()
    with session_scope(s3.database_url) as session:
        res = verify_chain(session)
        assert not res.valid and res.first_broken_id == 2
        assert "prev_hash mismatch" in (res.reason or "")


def test_one_page_pdf_export_and_tamper_demo(tmp_path: Path) -> None:
    settings, _ = _init_db(tmp_path)
    pdf_path = tmp_path / "case_P6-PDF-1.pdf"
    with session_scope(settings.database_url) as session:
        audit(_make_req("P6-PDF-1", country="AE"), session=session, settings=settings)
        review_case(
            session,
            "P6-PDF-1",
            action="approve",
            reviewer="analyst.meera",
            reason="Invoice matched",
        )
        pdf_bytes = generate_case_pdf(session, "P6-PDF-1", output_path=pdf_path)

    assert pdf_path.is_file() and pdf_bytes.startswith(b"%PDF-")
    page_count = len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))
    assert page_count == 1

    # Also verify no orphaned trigger issues after clean SQL check
    with session_scope(settings.database_url) as session:
        cnt = session.execute(text("SELECT COUNT(*) FROM audit_log")).scalar_one()
        assert int(cnt) >= 4
