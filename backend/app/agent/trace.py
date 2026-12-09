"""Checkpoint-diff execution tracer for LangGraph runs.

Reconstructs per-node execution steps (`name`, `start_time`, `duration_ms`, and
`key_state_change`) by diffing consecutive LangGraph checkpoint snapshots rather
than relying on `snapshot.metadata`, which may be incomplete or absent.
"""

from datetime import UTC, datetime
from typing import Any

from app.agent.schemas import TraceStep


def _parse_timestamp(raw_ts: Any) -> datetime:
    """Parse an ISO-8601 checkpoint timestamp into an aware UTC datetime."""
    if isinstance(raw_ts, datetime):
        return raw_ts if raw_ts.tzinfo is not None else raw_ts.replace(tzinfo=UTC)
    text = str(raw_ts).replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _summarize_changed_value(key: str, value: Any) -> Any:
    """Create a concise summary of a changed state value for trace inspection."""
    if key == "retrieved_rules" and isinstance(value, list):
        return [str(item.get("rule_id", "")) for item in value if isinstance(item, dict)]
    if key == "decision" and isinstance(value, dict):
        return {
            "verdict": value.get("verdict"),
            "risk_score": value.get("risk_score"),
            "config_version": value.get("config_version"),
        }
    if key == "explanation" and isinstance(value, dict):
        return {
            "summary": str(value.get("summary", ""))[:100],
            "reasons_count": len(value.get("reasons", [])),
        }
    if key == "request" and isinstance(value, dict):
        return {
            "request_id": value.get("request_id"),
            "amount": value.get("amount"),
            "currency": value.get("currency"),
            "purpose_code": value.get("purpose_code"),
        }
    return value


def diff_state_snapshots(
    prev_values: dict[str, Any],
    curr_values: dict[str, Any],
) -> dict[str, Any]:
    """Return keys added or modified between two consecutive checkpoint state dicts."""
    changes: dict[str, Any] = {}
    for key, curr_val in curr_values.items():
        if key not in prev_values or prev_values[key] != curr_val:
            changes[key] = _summarize_changed_value(key, curr_val)
    return changes


def build_trace_from_history(history_newest_first: list[Any]) -> list[TraceStep]:
    """Reconstruct ordered TraceStep records by diffing consecutive state snapshots."""
    chronological = list(reversed(history_newest_first))
    steps: list[TraceStep] = []

    for prev_snap, curr_snap in zip(chronological, chronological[1:], strict=False):
        next_nodes = getattr(prev_snap, "next", ()) or ()
        if not next_nodes or str(next_nodes[0]) == "__start__":
            continue

        node_name = str(next_nodes[0])
        start_dt = _parse_timestamp(prev_snap.created_at)
        end_dt = _parse_timestamp(curr_snap.created_at)
        duration_ms = round(max(0.0, (end_dt - start_dt).total_seconds() * 1000), 3)

        prev_vals = dict(getattr(prev_snap, "values", {}) or {})
        curr_vals = dict(getattr(curr_snap, "values", {}) or {})
        key_state_change = diff_state_snapshots(prev_vals, curr_vals)

        steps.append(
            TraceStep(
                name=node_name,
                start_time=start_dt.isoformat(),
                duration_ms=duration_ms,
                key_state_change=key_state_change,
            )
        )

    return steps
