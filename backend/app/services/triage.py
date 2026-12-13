"""Tiered compliance triage routing deterministic decisions vs full LangGraph agent.

Tier 0 handles clear approvals (`APPROVED`) and hard rule failures (`REJECTED`)
using deterministic rules and rule-cited template explanations with zero LLM
calls. Tier 1 escalates `NEEDS_REVIEW` cases to the full RAG + LangGraph agent.
"""

import time
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agent.graph import run_agent
from app.agent.schemas import StructuredExplanation, TraceStep
from app.agent.validators import build_template_explanation
from app.core.config import Settings, get_settings
from app.core.llm import GeminiLLMClient
from app.rules.engine import evaluate
from app.rules.schemas import CustomerHistory, InputErrorResponse, RemittanceRequest


class TriageOutcome(BaseModel):
    """Unified result produced by Tier 0 (rules-only) or Tier 1 (full agent)."""

    verdict: Literal["APPROVED", "NEEDS_REVIEW", "REJECTED"]
    risk_score: int
    tier: Literal["TIER_0", "TIER_1"]
    rule_ids: list[str]
    decision: dict[str, Any]
    explanation: StructuredExplanation
    explanation_source: Literal["llm", "template", "none"]
    degraded: bool = False
    degraded_reason: str | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)
    llm_calls: int = 0
    latency_ms: float = 0.0
    config_version: str


def triage_request(
    request: RemittanceRequest,
    *,
    history: CustomerHistory | None = None,
    settings: Settings | None = None,
    llm_client: GeminiLLMClient | None = None,
) -> TriageOutcome | InputErrorResponse:
    """Evaluate request deterministically and escalate only NEEDS_REVIEW cases to Tier 1."""
    cfg = settings or get_settings()
    t0 = time.perf_counter()
    start_iso = datetime.now(tz=UTC).isoformat()

    eval_result = evaluate(request, history=history)
    if isinstance(eval_result, InputErrorResponse):
        return eval_result

    decision_dict = eval_result.model_dump(mode="json")
    fired_ids = [r["rule_id"] for r in decision_dict["results"] if r["status"] != "pass"]
    rule_ids = fired_ids or [r["rule_id"] for r in decision_dict["results"]]

    if eval_result.verdict in {"APPROVED", "REJECTED"}:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        explanation = build_template_explanation(decision_dict, retrieved_rules=[])
        trace = [
            TraceStep(
                name="tier0_rules",
                start_time=start_iso,
                duration_ms=elapsed_ms,
                key_state_change={
                    "tier": "TIER_0",
                    "verdict": eval_result.verdict,
                    "risk_score": eval_result.risk_score,
                    "rule_ids": rule_ids,
                },
            )
        ]
        return TriageOutcome(
            verdict=eval_result.verdict,
            risk_score=eval_result.risk_score,
            tier="TIER_0",
            rule_ids=rule_ids,
            decision=decision_dict,
            explanation=explanation,
            explanation_source="template",
            citations=[{"rule_id": rid, "source": "rules_engine"} for rid in rule_ids],
            trace=trace,
            llm_calls=0,
            latency_ms=elapsed_ms,
            config_version=eval_result.config_version,
        )

    agent_out = run_agent(
        request.model_dump_json(),
        settings=cfg,
        llm_client=llm_client,
        history=history,
    )
    total_ms = round((time.perf_counter() - t0) * 1000, 2)
    agent_decision = (agent_out.tool_evidence or {}).get("decision") or decision_dict
    explanation = agent_out.explanation or build_template_explanation(agent_decision, [])

    score = agent_out.risk_score if agent_out.risk_score is not None else eval_result.risk_score
    return TriageOutcome(
        verdict="NEEDS_REVIEW",
        risk_score=int(score),
        tier="TIER_1",
        rule_ids=rule_ids,
        decision=agent_decision,
        explanation=explanation,
        explanation_source=agent_out.explanation_source,
        degraded=agent_out.degraded,
        degraded_reason=agent_out.degraded_reason,
        citations=agent_out.citations,
        trace=agent_out.trace,
        llm_calls=agent_out.llm_calls,
        latency_ms=total_ms,
        config_version=str(agent_decision.get("config_version", eval_result.config_version)),
    )
