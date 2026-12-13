"""Append-only SHA-256 hash-chained audit log and chain verifier (Phase 6).

Every audit run, tier decision, verdict, human review action, and config version
change is written to the `audit_log` table with `entry_hash = SHA-256(prev_hash + canonical_json)`.
SQLite BEFORE UPDATE/DELETE triggers abort mutations at the database engine level.
"""

import hashlib
import json
import threading
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import AuditLogEntry, utc_now

GENESIS_HASH = "0" * 64
_CHAIN_LOCK = threading.RLock()


class ChainVerificationResult(BaseModel):
    """Outcome of verifying the full `audit_log` cryptographic hash chain."""

    valid: bool
    checked_entries: int
    head_hash: str
    first_broken_id: int | None = None
    reason: str | None = None


def canonical_json(data: Any) -> str:
    """Serialize any JSON-like structure deterministically for hashing."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_text(raw: str) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a UTF-8 string."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_entry_hash(
    *,
    prev_hash: str,
    event_type: str,
    case_id: int | None,
    payload_hash: str,
    actor: str,
    timestamp: str,
) -> str:
    """Compute entry_hash as SHA-256 of prev_hash concatenated with canonical event JSON."""
    event_body = canonical_json(
        {
            "event_type": event_type,
            "case_id": case_id,
            "payload_hash": payload_hash,
            "actor": actor,
            "timestamp": timestamp,
        }
    )
    return sha256_text(prev_hash + event_body)


def ensure_audit_log_triggers(session: Session) -> None:
    """Create SQLite BEFORE UPDATE and BEFORE DELETE triggers if absent."""
    bind = session.get_bind()
    if bind.dialect.name != "sqlite":
        return
    session.execute(
        text(
            """
            CREATE TRIGGER IF NOT EXISTS prevent_audit_log_update
            BEFORE UPDATE ON audit_log
            BEGIN
                SELECT RAISE(ABORT, 'audit_log is append-only: UPDATE is forbidden');
            END;
            """
        )
    )
    session.execute(
        text(
            """
            CREATE TRIGGER IF NOT EXISTS prevent_audit_log_delete
            BEFORE DELETE ON audit_log
            BEGIN
                SELECT RAISE(ABORT, 'audit_log is append-only: DELETE is forbidden');
            END;
            """
        )
    )


def append_audit_event(
    session: Session,
    *,
    event_type: str,
    payload: Mapping[str, Any],
    actor: str = "system",
    case_id: int | None = None,
    timestamp: str | None = None,
) -> AuditLogEntry:
    """Append a single hash-chained event row to `audit_log` and return it."""
    with _CHAIN_LOCK:
        latest = session.scalar(select(AuditLogEntry).order_by(AuditLogEntry.id.desc()).limit(1))
        prev_hash = latest.entry_hash if latest is not None else GENESIS_HASH
        canon_payload = canonical_json(dict(payload))
        payload_hash = sha256_text(canon_payload)
        ts_str = timestamp or utc_now().isoformat()
        entry_hash = compute_entry_hash(
            prev_hash=prev_hash,
            event_type=event_type,
            case_id=case_id,
            payload_hash=payload_hash,
            actor=actor,
            timestamp=ts_str,
        )
        row = AuditLogEntry(
            event_type=event_type,
            case_id=case_id,
            payload_hash=payload_hash,
            payload_json=canon_payload,
            actor=actor,
            timestamp=ts_str,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        session.add(row)
        session.flush()
        return row


def record_config_version_if_changed(
    session: Session,
    *,
    config_version: str,
    actor: str = "system",
) -> AuditLogEntry | None:
    """Append CONFIG_VERSION_CHANGED when the active rules config version differs from last."""
    latest = session.scalar(
        select(AuditLogEntry)
        .where(AuditLogEntry.event_type == "CONFIG_VERSION_CHANGED")
        .order_by(AuditLogEntry.id.desc())
        .limit(1)
    )
    prev_version: str | None = None
    if latest is not None:
        try:
            prev_version = json.loads(latest.payload_json).get("config_version")
        except json.JSONDecodeError:
            prev_version = None
    if prev_version == config_version:
        return None
    return append_audit_event(
        session,
        event_type="CONFIG_VERSION_CHANGED",
        actor=actor,
        case_id=None,
        payload={
            "previous_config_version": prev_version,
            "config_version": config_version,
        },
    )


def verify_chain(session: Session) -> ChainVerificationResult:
    """Recompute every entry hash in order and identify the first broken entry if any."""
    entries = list(session.scalars(select(AuditLogEntry).order_by(AuditLogEntry.id.asc())).all())
    if not entries:
        return ChainVerificationResult(valid=True, checked_entries=0, head_hash=GENESIS_HASH)

    expected_prev = GENESIS_HASH
    checked = 0
    for entry in entries:
        if entry.prev_hash != expected_prev:
            return ChainVerificationResult(
                valid=False,
                checked_entries=checked,
                head_hash=expected_prev,
                first_broken_id=entry.id,
                reason=(
                    f"prev_hash mismatch at id={entry.id}: "
                    f"expected {expected_prev[:12]}..., got {entry.prev_hash[:12]}..."
                ),
            )
        recomputed_payload_hash = sha256_text(entry.payload_json)
        if recomputed_payload_hash != entry.payload_hash:
            return ChainVerificationResult(
                valid=False,
                checked_entries=checked,
                head_hash=expected_prev,
                first_broken_id=entry.id,
                reason=(
                    f"payload_hash mismatch at id={entry.id}: "
                    f"stored {entry.payload_hash[:12]}..., "
                    f"computed {recomputed_payload_hash[:12]}..."
                ),
            )
        recomputed_entry_hash = compute_entry_hash(
            prev_hash=entry.prev_hash,
            event_type=entry.event_type,
            case_id=entry.case_id,
            payload_hash=entry.payload_hash,
            actor=entry.actor,
            timestamp=entry.timestamp,
        )
        if recomputed_entry_hash != entry.entry_hash:
            return ChainVerificationResult(
                valid=False,
                checked_entries=checked,
                head_hash=expected_prev,
                first_broken_id=entry.id,
                reason=(
                    f"entry_hash mismatch at id={entry.id}: "
                    f"stored {entry.entry_hash[:12]}..., computed {recomputed_entry_hash[:12]}..."
                ),
            )
        expected_prev = entry.entry_hash
        checked += 1

    return ChainVerificationResult(valid=True, checked_entries=checked, head_hash=expected_prev)


def get_chain_head(session: Session) -> tuple[str, int | None]:
    """Return `(head_hash, latest_entry_id)` for the current `audit_log` chain."""
    latest = session.scalar(select(AuditLogEntry).order_by(AuditLogEntry.id.desc()).limit(1))
    if latest is None:
        return GENESIS_HASH, None
    return latest.entry_hash, latest.id
