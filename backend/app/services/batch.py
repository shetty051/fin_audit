"""Bounded-concurrency batch CSV remittance auditor and CLI summary runner.

Run from `backend/` as:
`python -m app.services.batch path/to/file.csv`
Processes up to 1000 rows concurrently while serializing audit_log chain commits,
then prints counts by verdict/tier, LLM calls saved versus full-agent mode, and time.
"""

import argparse
import csv
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.llm import GeminiLLMClient
from app.db.repository import get_customer_history
from app.db.session import get_database_url, get_session_factory
from app.rules.schemas import InputErrorResponse
from app.services.audit_service import (
    AuditResult,
    parse_audit_request,
    persist_audit_outcome,
)
from app.services.triage import triage_request


class BatchSummary(BaseModel):
    """Aggregate statistics returned and printed after a batch CSV run."""

    total_rows: int
    processed: int
    errors: int
    counts_by_verdict: dict[str, int]
    counts_by_tier: dict[str, int]
    llm_calls_used: int
    llm_calls_always_agent_baseline: int
    llm_calls_saved: int
    degraded: bool = False
    degraded_reason: str | None = None
    total_ms: float


def _row_to_payload(row: dict[str, str]) -> dict[str, Any]:
    raw_docs = (row.get("documents") or "").strip()
    docs = [d.strip() for d in raw_docs.replace(";", "|").split("|") if d.strip()]
    is_new_raw = (row.get("beneficiary_is_new") or row.get("is_new") or "true").strip().lower()
    return {
        "request_id": (row.get("request_id") or "").strip(),
        "direction": (row.get("direction") or "outward").strip().lower(),
        "customer": {
            "id": (row.get("customer_id") or "").strip(),
            "kyc_tier": int((row.get("kyc_tier") or "1").strip()),
            "residency": (row.get("residency") or "IN").strip(),
        },
        "beneficiary": {
            "name": (row.get("beneficiary_name") or "").strip(),
            "country": (row.get("beneficiary_country") or "").strip(),
            "is_new": is_new_raw in {"true", "1", "yes"},
        },
        "amount": (row.get("amount") or "0").strip(),
        "currency": (row.get("currency") or "INR").strip(),
        "purpose_code": (row.get("purpose_code") or "").strip(),
        "documents": docs,
        "notes": (row.get("notes") or "").strip(),
    }


def process_batch_csv(
    csv_path: Path,
    *,
    settings: Settings | None = None,
    llm_client: GeminiLLMClient | None = None,
) -> BatchSummary:
    """Process up to `settings.batch_max_rows` CSV rows concurrently and persist every case."""
    cfg = settings or get_settings()
    if not csv_path.is_file():
        raise FileNotFoundError(f"Batch CSV file not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    if len(rows) > cfg.batch_max_rows:
        raise ValueError(
            f"Batch CSV has {len(rows)} rows, exceeding maximum limit of {cfg.batch_max_rows}."
        )

    if cfg.enable_rag:
        from app.rag.indexing import ensure_index
        from app.rag.retrieval import _get_ranker

        ensure_index(cfg)
        _get_ranker(cfg.flashrank_model_name, str(cfg.flashrank_cache_dir))

    db_url = get_database_url(cfg)
    engine, factory = get_session_factory(db_url, settings=cfg)
    persist_lock = threading.Lock()

    def _process_one(row: dict[str, str]) -> AuditResult | InputErrorResponse:
        try:
            payload = _row_to_payload(row)
        except (ValueError, KeyError) as exc:
            return InputErrorResponse(error_code="INVALID_CSV_ROW", message=str(exc))

        parsed = parse_audit_request(payload)
        if isinstance(parsed, InputErrorResponse):
            return parsed

        read_session = factory()
        try:
            history = get_customer_history(read_session, parsed.customer.id)
        finally:
            read_session.close()

        outcome = triage_request(parsed, history=history, settings=cfg, llm_client=llm_client)
        if isinstance(outcome, InputErrorResponse):
            return outcome

        # Serialize case + hash-chained audit_log writes to keep the chain strictly linear.
        with persist_lock:
            write_session = factory()
            try:
                res = persist_audit_outcome(parsed, outcome, session=write_session)
                write_session.commit()
                return res
            except Exception:
                write_session.rollback()
                raise
            finally:
                write_session.close()

    t0 = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=cfg.batch_concurrency) as pool:
            outcomes = list(pool.map(_process_one, rows))
    finally:
        engine.dispose()

    total_ms = round((time.perf_counter() - t0) * 1000, 2)
    verdict_counts: Counter[str] = Counter()
    tier_counts: Counter[str] = Counter()
    llm_calls_used = 0
    processed = 0
    errors = 0
    degraded_reasons: list[str] = []

    for item in outcomes:
        if isinstance(item, InputErrorResponse):
            errors += 1
            verdict_counts["ERROR"] += 1
        else:
            processed += 1
            verdict_counts[item.verdict] += 1
            tier_counts[item.tier] += 1
            llm_calls_used += item.llm_calls
            if item.degraded and item.degraded_reason:
                degraded_reasons.append(item.degraded_reason)

    baseline_calls = processed
    calls_saved = max(0, baseline_calls - llm_calls_used)

    return BatchSummary(
        total_rows=len(rows),
        processed=processed,
        errors=errors,
        counts_by_verdict=dict(sorted(verdict_counts.items())),
        counts_by_tier=dict(sorted(tier_counts.items())),
        llm_calls_used=llm_calls_used,
        llm_calls_always_agent_baseline=baseline_calls,
        llm_calls_saved=calls_saved,
        degraded=bool(degraded_reasons),
        degraded_reason=degraded_reasons[0] if degraded_reasons else None,
        total_ms=total_ms,
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `python -m app.services.batch`."""
    parser = argparse.ArgumentParser(description="Run FinAudit batch CSV compliance processing.")
    parser.add_argument("csv_path", type=Path, help="Path to CSV batch file (<= 1000 rows).")
    args = parser.parse_args(argv)
    summary = process_batch_csv(args.csv_path)
    print(summary.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
