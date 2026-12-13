"""Add human review columns to cases and append-only hash-chained audit_log table.

Revision ID: 0002_review_and_audit_log
Revises: 0001_initial_schema
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_review_and_audit_log"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add review fields to cases, create audit_log table, and attach SQLite triggers."""
    op.add_column("cases", sa.Column("final_decision", sa.String(length=32), nullable=True))
    op.add_column("cases", sa.Column("reviewer", sa.String(length=128), nullable=True))
    op.add_column("cases", sa.Column("review_reason", sa.Text(), nullable=True))
    op.add_column(
        "cases",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=True),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("actor", sa.String(length=128), nullable=False),
        sa.Column("timestamp", sa.String(length=64), nullable=False),
        sa.Column("prev_hash", sa.String(length=64), nullable=False),
        sa.Column("entry_hash", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_event_type", "audit_log", ["event_type"])
    op.create_index("ix_audit_log_case_id", "audit_log", ["case_id"])

    if op.get_bind().dialect.name == "sqlite":
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS prevent_audit_log_update
            BEFORE UPDATE ON audit_log
            BEGIN
                SELECT RAISE(ABORT, 'audit_log is append-only: UPDATE is forbidden');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS prevent_audit_log_delete
            BEFORE DELETE ON audit_log
            BEGIN
                SELECT RAISE(ABORT, 'audit_log is append-only: DELETE is forbidden');
            END;
            """
        )


def downgrade() -> None:
    """Drop SQLite append-only triggers, audit_log table, and case review columns."""
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS prevent_audit_log_update;")
        op.execute("DROP TRIGGER IF EXISTS prevent_audit_log_delete;")

    op.drop_index("ix_audit_log_case_id", table_name="audit_log")
    op.drop_index("ix_audit_log_event_type", table_name="audit_log")
    op.drop_table("audit_log")

    op.drop_column("cases", "reviewed_at")
    op.drop_column("cases", "review_reason")
    op.drop_column("cases", "reviewer")
    op.drop_column("cases", "final_decision")
