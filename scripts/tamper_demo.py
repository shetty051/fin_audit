"""Live tamper-evidence demonstration for FinAudit's hash-chained audit_log (Phase 6).

Run from repository root (`C:\\dev\\finAudit`) as:
`.\backend\\.venv\\Scripts\\python.exe scripts\\tamper_demo.py`
Creates an isolated demo SQLite database, logs audits and a human review decision,
verifies trigger enforcement, simulates dropping triggers and editing one old row
with raw SQLite access, and shows `verify_chain()` pinpointing the corrupted row.
"""

import argparse
import json
import sqlite3
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from alembic.config import Config

from alembic import command

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.db.session import session_scope  # noqa: E402
from app.rules.schemas import BeneficiaryInfo, CustomerInfo, RemittanceRequest  # noqa: E402
from app.services.audit_log import verify_chain  # noqa: E402
from app.services.audit_service import audit  # noqa: E402
from app.services.review import review_case  # noqa: E402


def _upgrade_db(db_url: str) -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")


def run_demo(db_path: Path) -> int:
    """Execute the end-to-end tamper simulation on `db_path` and print each step."""
    if db_path.exists():
        db_path.unlink()
    db_url = f"sqlite:///{db_path.as_posix()}"
    _upgrade_db(db_url)
    settings = Settings(database_url=db_url, gemini_api_key="", embedding_mode="offline")

    print(f"=== FinAudit Audit-Log Tamper Demo ({db_path}) ===")
    with session_scope(db_url) as session:
        audit(
            RemittanceRequest(
                request_id="DEMO-APPROVE-01",
                direction="outward",
                customer=CustomerInfo(id="DEMO-C1", kyc_tier=3, residency="IN"),
                beneficiary=BeneficiaryInfo(
                    name="Boston Technical University", country="US", is_new=False
                ),
                amount=Decimal("250000.00"),
                currency="INR",
                purpose_code="P-EDU",
                documents=["admission_letter", "fee_invoice"],
            ),
            session=session,
            settings=settings,
        )
        audit(
            RemittanceRequest(
                request_id="DEMO-REVIEW-02",
                direction="outward",
                customer=CustomerInfo(id="DEMO-C2", kyc_tier=3, residency="IN"),
                beneficiary=BeneficiaryInfo(
                    name="Desert Pearl Trading", country="AE", is_new=False
                ),
                amount=Decimal("300000.00"),
                currency="INR",
                purpose_code="P-GIFT",
                documents=["relationship_declaration"],
            ),
            session=session,
            settings=settings,
        )
        review_case(
            session,
            "DEMO-REVIEW-02",
            action="approve",
            reviewer="analyst.priya",
            reason="Verified invoices and beneficiary relationship.",
        )

    with session_scope(db_url) as session:
        ok = verify_chain(session)
        print(
            f"[1] Initial verify_chain: valid={ok.valid}, "
            f"entries={ok.checked_entries}, head={ok.head_hash[:16]}..."
        )

    conn = sqlite3.connect(db_path)
    try:
        try:
            conn.execute("UPDATE audit_log SET actor = 'attacker' WHERE id = 2;")
            conn.commit()
        except sqlite3.DatabaseError as exc:
            print(f"[2] Direct UPDATE blocked by SQLite trigger: {exc}")

        target_row = conn.execute(
            "SELECT id, payload_json FROM audit_log WHERE event_type = 'VERDICT_RECORDED' LIMIT 1;"
        ).fetchone()
        target_id, raw_payload = int(target_row[0]), str(target_row[1])
        tampered = json.loads(raw_payload)
        tampered["verdict"] = "APPROVED" if tampered.get("verdict") != "APPROVED" else "REJECTED"

        print(f"[3] Attacker drops trigger and mutates payload_json on audit_log.id={target_id}...")
        conn.execute("DROP TRIGGER IF EXISTS prevent_audit_log_update;")
        conn.execute(
            "UPDATE audit_log SET payload_json = ? WHERE id = ?;",
            (json.dumps(tampered, sort_keys=True, separators=(",", ":")), target_id),
        )
        conn.commit()
    finally:
        conn.close()

    with session_scope(db_url) as session:
        broken = verify_chain(session)
        print(
            f"[4] Post-tamper verify_chain: valid={broken.valid}, "
            f"first_broken_id={broken.first_broken_id}, reason={broken.reason}"
        )
        return 0 if (not broken.valid and broken.first_broken_id == target_id) else 1


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for scripts/tamper_demo.py."""
    parser = argparse.ArgumentParser(description="Simulate raw DB tampering and verify detection.")
    parser.add_argument("--db", type=Path, default=None, help="Optional path to keep demo DB.")
    args = parser.parse_args(argv)
    if args.db is not None:
        return run_demo(args.db.resolve())
    with tempfile.TemporaryDirectory() as tmp_dir:
        return run_demo(Path(tmp_dir) / "tamper_demo.db")


if __name__ == "__main__":
    sys.exit(main())
