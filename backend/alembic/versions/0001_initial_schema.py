"""Initial FinAudit schema: customers, beneficiaries, transfers, and cases.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("kyc_tier", sa.Integer(), nullable=False),
        sa.Column("residency", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "beneficiaries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("country", sa.String(length=8), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_beneficiaries_customer_id", "beneficiaries", ["customer_id"])

    op.create_table(
        "transfers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("beneficiary_name", sa.String(length=256), nullable=False),
        sa.Column("beneficiary_country", sa.String(length=8), nullable=False),
        sa.Column("is_new_beneficiary", sa.Boolean(), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.String(length=32), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("amount_inr", sa.String(length=32), nullable=False),
        sa.Column("amount_usd", sa.String(length=32), nullable=False),
        sa.Column("purpose_code", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_transfers_request_id", "transfers", ["request_id"], unique=True)
    op.create_index("ix_transfers_customer_id", "transfers", ["customer_id"])
    op.create_index("ix_transfers_status", "transfers", ["status"])
    op.create_index("ix_transfers_created_at", "transfers", ["created_at"])

    op.create_table(
        "cases",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("request_json", sa.Text(), nullable=False),
        sa.Column("verdict", sa.String(length=32), nullable=False),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("rule_ids_json", sa.Text(), nullable=False),
        sa.Column("tier", sa.String(length=16), nullable=False),
        sa.Column("explanation_json", sa.Text(), nullable=False),
        sa.Column("explanation_source", sa.String(length=32), nullable=False),
        sa.Column("trace_json", sa.Text(), nullable=False),
        sa.Column("llm_calls", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("config_version", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cases_request_id", "cases", ["request_id"], unique=True)
    op.create_index("ix_cases_customer_id", "cases", ["customer_id"])
    op.create_index("ix_cases_verdict", "cases", ["verdict"])
    op.create_index("ix_cases_tier", "cases", ["tier"])


def downgrade() -> None:
    op.drop_index("ix_cases_tier", table_name="cases")
    op.drop_index("ix_cases_verdict", table_name="cases")
    op.drop_index("ix_cases_customer_id", table_name="cases")
    op.drop_index("ix_cases_request_id", table_name="cases")
    op.drop_table("cases")
    op.drop_index("ix_transfers_created_at", table_name="transfers")
    op.drop_index("ix_transfers_status", table_name="transfers")
    op.drop_index("ix_transfers_customer_id", table_name="transfers")
    op.drop_index("ix_transfers_request_id", table_name="transfers")
    op.drop_table("transfers")
    op.drop_index("ix_beneficiaries_customer_id", table_name="beneficiaries")
    op.drop_table("beneficiaries")
    op.drop_table("customers")
