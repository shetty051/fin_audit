"""Deterministic explanation validation and template fallbacks.

This module validates LLM-generated explanations against the Phase 1 engine
verdict and retrieved rule IDs, and provides deterministic template builders
used whenever retries are exhausted or Gemini is unavailable.
"""

import re
from typing import Any

from pydantic import ValidationError

from app.agent.schemas import ExplanationReason, StructuredExplanation

_NEGATED_VERDICT_RE = re.compile(
    r"\b(?:not|never|cannot|can't|won't|would\s+not|should\s+not|unable\s+to)"
    r"(?:\s+be)?\s+(?:approved|rejected|cleared)\b",
    re.IGNORECASE,
)

_VERDICT_CONFLICT_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "APPROVED": [
        re.compile(r"\bAPPROVED\b"),
        re.compile(
            r"\b(?:verdict|decision|status|transfer|request)\s*(?:is|:|was)?\s*"
            r"(?:hereby\s+)?approved\b",
            re.IGNORECASE,
        ),
        re.compile(r"\brecommend\s+approv(?:al|ing)\b", re.IGNORECASE),
    ],
    "REJECTED": [
        re.compile(r"\bREJECTED\b"),
        re.compile(
            r"\b(?:verdict|decision|status|transfer|request)\s*(?:is|:|was)?\s*"
            r"(?:hereby\s+)?rejected\b",
            re.IGNORECASE,
        ),
    ],
    "NEEDS_REVIEW": [
        re.compile(r"\bNEEDS_REVIEW\b"),
        re.compile(
            r"\b(?:verdict|decision|status)\s*(?:is|:|was)?\s*needs[\s_]+review\b",
            re.IGNORECASE,
        ),
    ],
}


def find_verdict_contradiction(text: str, expected_verdict: str) -> str | None:
    """Return a conflicting verdict label if text affirmatively claims a different verdict."""
    cleaned = _NEGATED_VERDICT_RE.sub(" ", text)
    for other_verdict, patterns in _VERDICT_CONFLICT_PATTERNS.items():
        if other_verdict == expected_verdict:
            continue
        for pattern in patterns:
            if pattern.search(cleaned):
                return other_verdict
    return None


def validate_explanation(
    raw_explanation: dict[str, Any] | StructuredExplanation | None,
    *,
    expected_verdict: str | None,
    allowed_rule_ids: set[str],
    mode: str,
) -> str | None:
    """Validate explanation JSON, cited rule IDs, and verdict consistency."""
    if raw_explanation is None:
        return "Explanation is missing."

    try:
        parsed = (
            raw_explanation
            if isinstance(raw_explanation, StructuredExplanation)
            else StructuredExplanation.model_validate(raw_explanation)
        )
    except ValidationError as exc:
        return f"Invalid explanation JSON structure: {exc}"

    if not parsed.summary.strip():
        return "Explanation summary must not be empty."
    if not parsed.reasons:
        return "Explanation must include at least one rule-cited reason."

    invalid_ids = [
        reason.rule_id
        for reason in parsed.reasons
        if reason.rule_id.strip().upper() not in allowed_rule_ids
    ]
    if invalid_ids:
        return (
            f"Explanation cited rule_id(s) {invalid_ids} not in fired/retrieved set "
            f"{sorted(allowed_rule_ids)}."
        )

    if mode == "audit" and expected_verdict is not None:
        texts_to_check = [parsed.summary, *(r.text for r in parsed.reasons)]
        for snippet in texts_to_check:
            conflict = find_verdict_contradiction(snippet, expected_verdict)
            if conflict is not None:
                return (
                    f"Explanation claimed conflicting verdict '{conflict}' when deterministic "
                    f"engine verdict is '{expected_verdict}'."
                )

    return None


def build_template_explanation(
    decision: dict[str, Any],
    retrieved_rules: list[dict[str, Any]],
) -> StructuredExplanation:
    """Build a deterministic template explanation strictly matching the engine Decision."""
    verdict = str(decision["verdict"])
    risk_score = int(decision["risk_score"])
    results = decision.get("results", [])
    by_rule = {str(r["rule_id"]).upper(): r for r in retrieved_rules}

    flagged = [r for r in results if r.get("status") != "pass"]
    selected = flagged if flagged else results

    reasons: list[ExplanationReason] = []
    for item in selected:
        rule_id = str(item["rule_id"])
        policy = by_rule.get(rule_id)
        doc_ref = f" (Policy: {policy['doc']})" if policy else ""
        reasons.append(
            ExplanationReason(
                rule_id=rule_id,
                text=f"{item['summary']}{doc_ref}",
            )
        )

    if verdict == "APPROVED":
        next_steps = ["Proceed with standard outward settlement and retain audit log."]
    elif verdict == "NEEDS_REVIEW":
        next_steps = [
            "Route to a compliance analyst to verify flagged documents, corridor, or watchlist hit."
        ]
    else:
        next_steps = ["Block transfer and notify sender of deterministic policy rejection."]

    cited_ids = ", ".join(r.rule_id for r in reasons)
    summary = (
        f"Deterministic compliance verdict is {verdict} (risk score {risk_score}/100; "
        f"rules: {cited_ids}) under config {decision.get('config_version', 'unknown')}."
    )
    return StructuredExplanation(summary=summary, reasons=reasons, next_steps=next_steps)


def build_template_policy_qa(
    query: str,
    retrieved_rules: list[dict[str, Any]],
) -> StructuredExplanation:
    """Build a deterministic citation-backed answer when Gemini is unavailable for policy Q&A."""
    if not retrieved_rules:
        return StructuredExplanation(
            summary=f"No matching policy sections were retrieved for query: '{query}'.",
            reasons=[],
            next_steps=["Verify policy index status and refine your search terms."],
        )

    reasons = [
        ExplanationReason(
            rule_id=str(rule["rule_id"]),
            text=(
                f"{rule.get('title', '')} ({rule.get('doc', '')}): "
                f"{str(rule.get('text', ''))[:240]}"
            ),
        )
        for rule in retrieved_rules[:3]
    ]
    top = retrieved_rules[0]
    return StructuredExplanation(
        summary=(
            f"Policy guidance from {top.get('doc', 'policy library')} "
            f"({top['rule_id']} - {top.get('title', '')})."
        ),
        reasons=reasons,
        next_steps=["Review the cited rule section(s) for exact thresholds and exceptions."],
    )
