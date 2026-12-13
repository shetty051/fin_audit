"""Synthetic database seeder generating 20 customers and ~300 transfers with planted patterns.

Run from `backend/` as:
`python -m app.db.seed` (or `python -m app.db.seed --reset`)
All records are strictly SYNTHETIC for development, behavioral testing, and demos.
"""

import argparse
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import Beneficiary, Case, Customer, Transfer
from app.db.session import session_scope


@dataclass(frozen=True)
class SeedSummary:
    """Counts of seeded synthetic records."""

    customers: int
    beneficiaries: int
    transfers: int
    skipped_existing: bool = False


def _add_tx(
    transfers: list[Transfer],
    *,
    tx_num: int,
    customer_id: str,
    ben_name: str,
    country: str,
    direction: str,
    amount_inr: Decimal,
    purpose_code: str,
    status: str,
    created_at: datetime,
    is_new: bool = False,
) -> int:
    usd = (amount_inr / Decimal("84.00")).quantize(Decimal("0.01"))
    transfers.append(
        Transfer(
            request_id=f"SYN-TX-{tx_num:04d}",
            customer_id=customer_id,
            beneficiary_name=ben_name,
            beneficiary_country=country,
            is_new_beneficiary=is_new,
            direction=direction,
            amount=f"{amount_inr:.2f}",
            currency="INR",
            amount_inr=f"{amount_inr:.2f}",
            amount_usd=f"{usd:.2f}",
            purpose_code=purpose_code,
            status=status,
            created_at=created_at,
        )
    )
    return tx_num + 1


def _add_cust(
    customers: list[Customer],
    beneficiaries: list[Beneficiary],
    ref_now: datetime,
    *,
    cid: str,
    tier: int,
    ben_name: str,
    country: str,
    cust_days: int = 90,
    ben_days: int = 60,
) -> None:
    created = ref_now - timedelta(days=cust_days)
    customers.append(Customer(id=cid, kyc_tier=tier, residency="IN", created_at=created))
    beneficiaries.append(
        Beneficiary(
            customer_id=cid, name=ben_name, country=country,
            first_seen_at=ref_now - timedelta(days=ben_days),
        )
    )


def seed_database(
    session: Session,
    *,
    reset: bool = False,
    now: datetime | None = None,
) -> SeedSummary:
    """Populate 20 SYNTHETIC customers and ~300 SYNTHETIC transfers with planted patterns."""
    ref_now = now or datetime.now(tz=UTC)
    if reset:
        for tbl in (Case, Transfer, Beneficiary, Customer):
            session.execute(delete(tbl))
        session.flush()

    existing = session.scalar(select(func.count()).select_from(Customer)) or 0
    if existing > 0:
        return SeedSummary(
            customers=int(existing),
            beneficiaries=int(session.scalar(select(func.count()).select_from(Beneficiary)) or 0),
            transfers=int(session.scalar(select(func.count()).select_from(Transfer)) or 0),
            skipped_existing=True,
        )

    customers: list[Customer] = []
    beneficiaries: list[Beneficiary] = []
    transfers: list[Transfer] = []
    tx_num = 1
    corridors = [
        ("Boston Technical University", "US", "P-EDU", Decimal("420000.00")),
        ("London Academic Press", "GB", "P-TRAVEL", Decimal("168000.00")),
        ("Toronto General Hospital", "CA", "P-MED", Decimal("252000.00")),
        ("Elena Weber", "DE", "P-GIFT", Decimal("126000.00")),
        ("Kyoto Robotics Lab", "JP", "P-EDU", Decimal("336000.00")),
    ]

    # Customers 001..014: 14 baseline customers x 18 historical transfers = 252 transfers
    for idx in range(1, 15):
        cid = f"SYN-CUST-{idx:03d}"
        tier = (idx % 3) + 1
        ben, ctry, pur, amt = corridors[(idx - 1) % len(corridors)]
        _add_cust(
            customers, beneficiaries, ref_now,
            cid=cid, tier=tier, ben_name=ben, country=ctry, cust_days=180, ben_days=170,
        )
        cap = Decimal("120000.00") if tier == 1 else amt
        for t in range(18):
            tx_num = _add_tx(
                transfers, tx_num=tx_num, customer_id=cid, ben_name=ben, country=ctry,
                direction="outward", amount_inr=cap + Decimal(t * 1000), purpose_code=pur,
                status="APPROVED", created_at=ref_now - timedelta(days=15 + t * 5),
            )

    # Planted behavioural patterns (SYN-CUST-015 .. SYN-CUST-020)
    _add_cust(
        customers, beneficiaries, ref_now,
        cid="SYN-CUST-015", tier=3, ben_name="Clara Jensen", country="DE",
        cust_days=120, ben_days=100,
    )
    for i in range(10):
        ts = ref_now - timedelta(days=20 + i * 2)
        tx_num = _add_tx(
            transfers, tx_num=tx_num, customer_id="SYN-CUST-015", ben_name="Clara Jensen",
            country="DE", direction="outward", amount_inr=Decimal("2032800.00"),
            purpose_code="P-GIFT", status="APPROVED", created_at=ts,
        )

    _add_cust(
        customers, beneficiaries, ref_now,
        cid="SYN-CUST-016", tier=2, ben_name="Elena Weber", country="DE",
    )
    for i in range(6):
        ts = ref_now - timedelta(hours=1 + i * 2)
        tx_num = _add_tx(
            transfers, tx_num=tx_num, customer_id="SYN-CUST-016", ben_name="Elena Weber",
            country="DE", direction="outward", amount_inr=Decimal("50000.00"),
            purpose_code="P-GIFT", status="APPROVED", created_at=ts,
        )

    _add_cust(
        customers, beneficiaries, ref_now,
        cid="SYN-CUST-017", tier=2, ben_name="London Academic Press", country="GB",
    )
    for i in range(4):
        tx_num = _add_tx(
            transfers, tx_num=tx_num, customer_id="SYN-CUST-017", ben_name="London Academic Press",
            country="GB", direction="outward", amount_inr=Decimal("250000.00"),
            purpose_code="P-TRAVEL", status="APPROVED", created_at=ref_now - timedelta(days=1 + i),
        )

    _add_cust(
        customers, beneficiaries, ref_now,
        cid="SYN-CUST-018", tier=3, ben_name="Sydney Harbour Residences", country="AU", ben_days=80,
    )
    for i in range(8):
        ts = ref_now - timedelta(days=20 + i * 3)
        tx_num = _add_tx(
            transfers, tx_num=tx_num, customer_id="SYN-CUST-018",
            ben_name="Sydney Harbour Residences", country="AU", direction="outward",
            amount_inr=Decimal("50000.00"), purpose_code="P-FAMILY",
            status="APPROVED", created_at=ts,
        )

    _add_cust(
        customers, beneficiaries, ref_now,
        cid="SYN-CUST-019", tier=2, ben_name="Straits Custody Services", country="SG",
    )
    for i in range(6):
        ts = ref_now - timedelta(days=1 + i * 2)
        amt_rnd = Decimal("420000.00") if i % 2 == 0 else Decimal("410000.00")
        tx_num = _add_tx(
            transfers, tx_num=tx_num, customer_id="SYN-CUST-019",
            ben_name="Straits Custody Services", country="SG",
            direction="outward" if i % 2 == 0 else "inward",
            amount_inr=amt_rnd, purpose_code="P-GIFT", status="APPROVED", created_at=ts,
        )

    _add_cust(
        customers, beneficiaries, ref_now,
        cid="SYN-CUST-020", tier=2, ben_name="Boston Technical University", country="US",
        cust_days=120, ben_days=110,
    )
    for i in range(12):
        ctry = "US" if i % 2 == 0 else "GB"
        ben = "Boston Technical University" if ctry == "US" else "London Academic Press"
        ts = ref_now - timedelta(days=5 + i * 2)
        tx_num = _add_tx(
            transfers, tx_num=tx_num, customer_id="SYN-CUST-020", ben_name=ben, country=ctry,
            direction="outward", amount_inr=Decimal("100000.00"),
            purpose_code="P-EDU", status="APPROVED", created_at=ts,
        )

    session.add_all(customers)
    session.flush()
    session.add_all(beneficiaries)
    session.add_all(transfers)
    session.flush()
    return SeedSummary(
        customers=len(customers), beneficiaries=len(beneficiaries), transfers=len(transfers)
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `python -m app.db.seed`."""
    parser = argparse.ArgumentParser(description="Seed FinAudit SQLite DB with synthetic data.")
    parser.add_argument("--reset", action="store_true", help="Clear existing rows before seeding.")
    args = parser.parse_args(argv)
    with session_scope() as session:
        summary = seed_database(session, reset=args.reset)
    print(
        f"Seeded synthetic DB: customers={summary.customers}, "
        f"beneficiaries={summary.beneficiaries}, transfers={summary.transfers}, "
        f"skipped_existing={summary.skipped_existing}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
