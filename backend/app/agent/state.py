"""Typed LangGraph state definition for the FinAudit investigation workflow.

All values stored in `AgentState` are JSON-serializable primitives so LangGraph's
`MemorySaver` checkpointer snapshots every node transition cleanly for tracing.
"""

from typing import Any, Literal, TypedDict


class AgentState(TypedDict, total=False):
    """Shared state passed across router, intake, rules, retrieve, explain, and validate."""

    raw_input: str
    mode: Literal["audit", "policy_qa"]
    status: Literal["COMPLETED", "NEEDS_INFO"]
    missing_fields: list[str]
    request: dict[str, Any] | None
    decision: dict[str, Any] | None
    verdict: str | None
    risk_score: int | None
    retrieved_rules: list[dict[str, Any]]
    allowed_rule_ids: list[str]
    retrieval_degraded: bool
    explanation: dict[str, Any] | None
    explanation_source: Literal["llm", "template", "none"]
    validation_error: str | None
    retry_count: int
    llm_calls: int
    tokens_used: int
    llm_latency_ms: float
