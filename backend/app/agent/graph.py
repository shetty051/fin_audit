"""LangGraph StateGraph assembly and public `run_agent()` runner.

Connects `router`, `intake`, `rules`, `retrieve`, `explain`, and `validate`
with `MemorySaver` checkpointing, reconstructs the execution trace from
checkpoint history diffs, and returns `AgentOutput`.
"""

import time
from functools import partial
from typing import Any
from uuid import uuid4

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agent.intake import intake_node, router_node
from app.agent.nodes import (
    explain_node,
    retrieve_node,
    rules_node,
    validate_node,
)
from app.agent.schemas import AgentOutput, StructuredExplanation
from app.agent.state import AgentState
from app.agent.trace import build_trace_from_history
from app.core.config import Settings, get_settings
from app.core.llm import GeminiLLMClient, RunBudgetTracker
from app.rules.schemas import CustomerHistory


def _route_after_router(state: AgentState) -> str:
    return "intake" if state.get("mode") == "audit" else "retrieve"


def _route_after_intake(state: AgentState) -> str:
    return "rules" if state.get("status") == "COMPLETED" else END


def _route_after_rules(state: AgentState) -> str:
    return "retrieve" if state.get("decision") is not None else END


def _route_after_validate(state: AgentState) -> str:
    return "explain" if state.get("validation_error") else END


def build_agent_graph(
    *,
    settings: Settings | None = None,
    llm_client: GeminiLLMClient | None = None,
    tracker: RunBudgetTracker | None = None,
    history: CustomerHistory | None = None,
):
    """Compile the FinAudit LangGraph StateGraph with MemorySaver checkpointing."""
    cfg = settings or get_settings()
    llm = llm_client or GeminiLLMClient(settings=cfg)
    budget = tracker or RunBudgetTracker(max_calls=cfg.llm_run_call_budget)

    builder = StateGraph(AgentState)
    builder.add_node("router", partial(router_node, llm=llm, tracker=budget))
    builder.add_node("intake", partial(intake_node, llm=llm, tracker=budget))
    builder.add_node("rules", partial(rules_node, history=history))
    builder.add_node("retrieve", partial(retrieve_node, settings=cfg))
    builder.add_node("explain", partial(explain_node, llm=llm, tracker=budget))
    builder.add_node("validate", partial(validate_node, max_retries=cfg.agent_max_explain_retries))

    builder.add_edge(START, "router")
    builder.add_conditional_edges(
        "router", _route_after_router, {"intake": "intake", "retrieve": "retrieve"}
    )
    builder.add_conditional_edges("intake", _route_after_intake, {"rules": "rules", END: END})
    builder.add_conditional_edges("rules", _route_after_rules, {"retrieve": "retrieve", END: END})
    builder.add_edge("retrieve", "explain")
    builder.add_edge("explain", "validate")
    builder.add_conditional_edges(
        "validate", _route_after_validate, {"explain": "explain", END: END}
    )

    return builder.compile(checkpointer=MemorySaver())


def run_agent(
    raw_input: str,
    *,
    settings: Settings | None = None,
    llm_client: GeminiLLMClient | None = None,
    history: CustomerHistory | None = None,
) -> AgentOutput:
    """Execute the FinAudit LangGraph workflow and return structured output + trace."""
    cfg = settings or get_settings()
    tracker = RunBudgetTracker(max_calls=cfg.llm_run_call_budget)
    compiled = build_agent_graph(
        settings=cfg, llm_client=llm_client, tracker=tracker, history=history
    )

    config: dict[str, Any] = {"configurable": {"thread_id": f"run-{uuid4().hex}"}}
    initial_state: AgentState = {
        "raw_input": raw_input,
        "retry_count": 0,
        "llm_calls": 0,
        "tokens_used": 0,
        "llm_latency_ms": 0.0,
        "explanation_source": "none",
    }

    started = time.perf_counter()
    final_state: AgentState = compiled.invoke(initial_state, config=config)
    wall_latency_ms = round((time.perf_counter() - started) * 1000, 2)

    history = list(compiled.get_state_history(config))
    trace = build_trace_from_history(history)

    raw_expl = final_state.get("explanation")
    explanation = StructuredExplanation.model_validate(raw_expl) if raw_expl else None

    retrieved_rules = final_state.get("retrieved_rules", [])
    citations = [
        {
            "rule_id": item["rule_id"],
            "doc": item["doc"],
            "title": item["title"],
            "source": item.get("source"),
            "bm25_rank": item.get("bm25_rank"),
            "dense_rank": item.get("dense_rank"),
            "rerank_score": item.get("rerank_score"),
        }
        for item in retrieved_rules
    ]

    retrieval_degraded = bool(final_state.get("retrieval_degraded", False))
    degraded_reason = tracker.last_error_code or (
        "RETRIEVAL_DEGRADED" if retrieval_degraded else None
    )
    degraded = bool(tracker.last_error_code) or retrieval_degraded
    tool_evidence: dict[str, Any] = {
        "decision": final_state.get("decision"),
        "retrieval_degraded": retrieval_degraded,
        "retry_count": int(final_state.get("retry_count", 0)),
        "tokens_used": int(final_state.get("tokens_used", 0)),
    }

    return AgentOutput(
        mode=final_state.get("mode", "audit"),
        status=final_state.get("status", "COMPLETED"),
        missing_fields=list(final_state.get("missing_fields", [])),
        verdict=final_state.get("verdict"),
        risk_score=final_state.get("risk_score"),
        explanation=explanation,
        citations=citations,
        tool_evidence=tool_evidence,
        explanation_source=final_state.get("explanation_source", "none"),
        degraded=degraded,
        degraded_reason=degraded_reason,
        llm_calls=int(final_state.get("llm_calls", 0)),
        tokens_used=int(final_state.get("tokens_used", 0)),
        latency_ms=wall_latency_ms,
        trace=trace,
    )


def ask_policy(
    question: str,
    *,
    settings: Settings | None = None,
    llm_client: GeminiLLMClient | None = None,
) -> AgentOutput:
    """Answer a compliance policy question directly in `policy_qa` mode via RAG + validation."""
    cfg = settings or get_settings()
    llm = llm_client or GeminiLLMClient(settings=cfg)
    budget = RunBudgetTracker(max_calls=cfg.llm_run_call_budget)
    started = time.perf_counter()

    state: AgentState = {
        "raw_input": question.strip(),
        "mode": "policy_qa",
        "retry_count": 0,
        "llm_calls": 0,
        "tokens_used": 0,
        "llm_latency_ms": 0.0,
        "explanation_source": "none",
    }
    state.update(retrieve_node(state, settings=cfg))
    for _ in range(cfg.agent_max_explain_retries + 1):
        state.update(explain_node(state, llm=llm, tracker=budget))
        state.update(validate_node(state, max_retries=cfg.agent_max_explain_retries))
        if not state.get("validation_error"):
            break

    wall_ms = round((time.perf_counter() - started) * 1000, 2)
    raw_expl = state.get("explanation")
    explanation = StructuredExplanation.model_validate(raw_expl) if raw_expl else None
    retrieved_rules = state.get("retrieved_rules", [])
    retrieval_degraded = bool(state.get("retrieval_degraded", False))
    degraded = bool(budget.last_error_code) or retrieval_degraded
    degraded_reason = budget.last_error_code or (
        "RETRIEVAL_DEGRADED" if retrieval_degraded else None
    )
    citations = [
        {
            "rule_id": item["rule_id"],
            "doc": item["doc"],
            "title": item["title"],
            "source": item.get("source"),
            "bm25_rank": item.get("bm25_rank"),
            "dense_rank": item.get("dense_rank"),
            "rerank_score": item.get("rerank_score"),
        }
        for item in retrieved_rules
    ]
    return AgentOutput(
        mode="policy_qa",
        status="COMPLETED",
        explanation=explanation,
        citations=citations,
        tool_evidence={"retrieval_degraded": retrieval_degraded},
        explanation_source=state.get("explanation_source", "none"),
        degraded=degraded,
        degraded_reason=degraded_reason,
        llm_calls=int(state.get("llm_calls", 0)),
        tokens_used=int(state.get("tokens_used", 0)),
        latency_ms=wall_ms,
    )
