"""Add nullable decision_json column to cases for rule-by-rule evidence persistence.

Revision ID: 0003_case_decision_json
Revises: 0002_review_and_audit_log
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_case_decision_json"
down_revision: str | None = "0002_review_and_audit_log"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add decision_json column to cases."""
    op.add_column("cases", sa.Column("decision_json", sa.Text(), nullable=True))


def downgrade() -> None:
    """Drop decision_json column from cases."""
    op.drop_column("cases", "decision_json")
