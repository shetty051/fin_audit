"""Routing and intake nodes for the FinAudit LangGraph agent.

`router_node` classifies inputs into `audit` or `policy_qa` (using a fast JSON
shortcut before falling back to few-shot Gemini classification). `intake_node`
validates JSON payloads or extracts `RemittanceRequest` from plain English.
"""

import json
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from app.agent.schemas import IntakeExtraction, RouterClassification
from app.agent.state import AgentState
from app.core.llm import GeminiLLMClient, RunBudgetTracker


def usage_delta(state: AgentState, calls: int, tokens: int, latency_ms: float) -> dict[str, Any]:
    """Accumulate LLM call, token, and latency counters into AgentState."""
    return {
        "llm_calls": int(state.get("llm_calls", 0)) + calls,
        "tokens_used": int(state.get("tokens_used", 0)) + tokens,
        "llm_latency_ms": round(float(state.get("llm_latency_ms", 0.0)) + latency_ms, 2),
    }


def router_node(
    state: AgentState,
    *,
    llm: GeminiLLMClient,
    tracker: RunBudgetTracker,
) -> dict[str, Any]:
    """Decide `audit` vs `policy_qa` via JSON shortcut or few-shot LLM classification."""
    raw_input = state["raw_input"].strip()
    try:
        parsed = json.loads(raw_input)
        if isinstance(parsed, dict):
            return {"mode": "audit"}
    except json.JSONDecodeError:
        if raw_input.startswith(("{", "[")):
            return {"mode": "audit"}

    prompt = (
        "Classify the user input as either 'audit' (evaluating a specific remittance transfer) "
        "or 'policy_qa' (asking a general compliance or policy question).\n\n"
        "Examples:\n"
        "- 'Priya wants to send 12,000 USD to University of Toronto for tuition' -> audit\n"
        "- '{\"amount\": 5000, \"beneficiary\": {\"name\": \"X\"}}' -> audit\n"
        "- 'What is the annual outward remittance limit?' -> policy_qa\n"
        "- 'Which documents are required for P-INVEST?' -> policy_qa\n\n"
        f"Input:\n{raw_input}"
    )
    res = llm.generate_structured(prompt, RouterClassification, tracker=tracker)
    usage = usage_delta(state, res.calls_used, res.tokens_used, res.latency_ms)
    if res.ok and res.parsed is not None:
        return {"mode": res.parsed.mode, **usage}

    lowered = raw_input.lower()
    is_question = "?" in raw_input or lowered.startswith(
        ("what ", "which ", "how ", "why ", "when ")
    )
    has_transfer_cue = any(w in lowered for w in ("wants to send", "remit ", "transfer ", "wire "))
    return {"mode": "audit" if (has_transfer_cue and not is_question) else "policy_qa", **usage}


def _extract_missing_from_validation(exc: ValidationError) -> list[str]:
    missing = [
        ".".join(str(p) for p in err["loc"])
        for err in exc.errors()
        if err["type"] == "missing"
    ]
    return missing or [".".join(str(p) for p in err["loc"]) for err in exc.errors()]


def intake_node(
    state: AgentState,
    *,
    llm: GeminiLLMClient,
    tracker: RunBudgetTracker,
) -> dict[str, Any]:
    """Validate JSON request or extract RemittanceRequest from plain English via Gemini."""
    from app.rules.schemas import RemittanceRequest

    raw_input = state["raw_input"].strip()
    try:
        parsed = json.loads(raw_input)
        if isinstance(parsed, dict):
            try:
                req = RemittanceRequest.model_validate(parsed)
                return {
                    "status": "COMPLETED",
                    "missing_fields": [],
                    "request": req.model_dump(mode="json"),
                }
            except ValidationError as exc:
                return {
                    "status": "NEEDS_INFO",
                    "missing_fields": _extract_missing_from_validation(exc),
                    "request": None,
                }
    except json.JSONDecodeError:
        if raw_input.startswith(("{", "[")):
            return {
                "status": "NEEDS_INFO",
                "missing_fields": ["valid_json_object"],
                "request": None,
            }

    prompt = (
        "Extract a remittance transfer request from the plain-English text below.\n"
        "Set any unstated fields to null and list missing required fields in `missing_fields`.\n"
        "Required fields: amount, currency, beneficiary_name, beneficiary_country (2-letter ISO), "
        "purpose_code (P-EDU, P-TRAVEL, P-GIFT, P-MED, P-FAMILY, P-INVEST, P-PROPERTY, "
        "P-PROHIBITED-EXAMPLE, P-CRYPTO), customer_id, kyc_tier (1-3), residency.\n\n"
        f"Text:\n{raw_input}"
    )
    res = llm.generate_structured(prompt, IntakeExtraction, tracker=tracker)
    usage = usage_delta(state, res.calls_used, res.tokens_used, res.latency_ms)
    if not res.ok or res.parsed is None:
        return {
            "status": "NEEDS_INFO",
            "missing_fields": [
                "amount",
                "currency",
                "customer.kyc_tier",
                "customer.residency",
                "beneficiary.name",
                "beneficiary.country",
                "purpose_code",
            ],
            "request": None,
            **usage,
        }

    ext: IntakeExtraction = res.parsed
    required_map = {
        "amount": ext.amount,
        "currency": ext.currency,
        "customer.id": ext.customer_id,
        "customer.kyc_tier": ext.kyc_tier,
        "customer.residency": ext.residency,
        "beneficiary.name": ext.beneficiary_name,
        "beneficiary.country": ext.beneficiary_country,
        "purpose_code": ext.purpose_code,
    }
    missing = sorted(
        {*(k for k, v in required_map.items() if v is None or v == ""), *ext.missing_fields}
    )
    if missing:
        return {"status": "NEEDS_INFO", "missing_fields": missing, "request": None, **usage}

    candidate = {
        "request_id": ext.request_id or f"NL-{uuid4().hex[:8].upper()}",
        "direction": ext.direction or "outward",
        "customer": {
            "id": ext.customer_id,
            "kyc_tier": ext.kyc_tier,
            "residency": ext.residency,
        },
        "beneficiary": {
            "name": ext.beneficiary_name,
            "country": ext.beneficiary_country,
            "is_new": True if ext.beneficiary_is_new is None else ext.beneficiary_is_new,
        },
        "amount": ext.amount,
        "currency": ext.currency,
        "purpose_code": ext.purpose_code,
        "documents": ext.documents,
        "fy_to_date_usd": ext.fy_to_date_usd or "0.00",
        "notes": ext.notes,
    }
    try:
        validated = RemittanceRequest.model_validate(candidate)
    except ValidationError as exc:
        return {
            "status": "NEEDS_INFO",
            "missing_fields": _extract_missing_from_validation(exc),
            "request": None,
            **usage,
        }

    return {
        "status": "COMPLETED",
        "missing_fields": [],
        "request": validated.model_dump(mode="json"),
        **usage,
    }
