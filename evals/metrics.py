"""Metric aggregation and plain-English extraction scoring for FinAudit evaluations."""

import math
from collections import defaultdict
from typing import Any

from app.agent.intake import intake_node
from app.core.config import Settings
from app.core.llm import GeminiLLMClient, RunBudgetTracker


def p95(values: list[float]) -> float:
    """Return the 95th percentile of a list of numeric latencies."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return round(ordered[idx], 3)


def evaluate_extraction(
    cases: list[dict[str, Any]], settings: Settings
) -> tuple[float, int, list[dict[str, Any]]]:
    """Measure field-level exact extraction accuracy, LLM calls, and mismatches."""
    llm = GeminiLLMClient(settings=settings)
    total_fields = 0
    matched_fields = 0
    total_calls = 0
    mismatches: list[dict[str, Any]] = []

    for case in cases:
        tracker = RunBudgetTracker(max_calls=settings.llm_run_call_budget)
        out = intake_node({"raw_input": case["text"]}, llm=llm, tracker=tracker)
        total_calls += tracker.calls
        expected = case["expected"]
        req = out.get("request") or {}
        actual_missing = sorted(out.get("missing_fields", []))

        raw_amt = req.get("amount")
        norm_amt = str(raw_amt).rstrip("0").rstrip(".") if raw_amt else None
        actual_map = {
            "direction": req.get("direction"),
            "customer_id": (req.get("customer") or {}).get("id"),
            "kyc_tier": (req.get("customer") or {}).get("kyc_tier"),
            "residency": (req.get("customer") or {}).get("residency"),
            "beneficiary_name": (req.get("beneficiary") or {}).get("name"),
            "beneficiary_country": (req.get("beneficiary") or {}).get("country"),
            "amount": norm_amt,
            "currency": req.get("currency"),
            "purpose_code": req.get("purpose_code"),
            "documents": sorted(req.get("documents", [])) if req else [],
            "missing_fields": actual_missing,
        }
        for key, exp_val in expected.items():
            total_fields += 1
            norm_exp = sorted(exp_val) if isinstance(exp_val, list) else exp_val
            act_val = actual_map.get(key)
            if act_val == norm_exp:
                matched_fields += 1
            else:
                mismatches.append(
                    {"id": case["id"], "field": key, "expected": norm_exp, "actual": act_val}
                )

    acc = round(100.0 * matched_fields / total_fields, 2) if total_fields else 0.0
    return acc, total_calls, mismatches


def build_eval_summary(
    *,
    mode: str,
    records: list[dict[str, Any]],
    golden_count: int,
    redteam_count: int,
    extraction_count: int,
    extraction_acc: float | None,
    extraction_llm_calls: int = 0,
    extraction_mismatches: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Aggregate per-case evaluation records into headline and per-category metrics."""
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_cat[rec["category"]].append(rec)

    cat_summary = {
        cat: {
            "passed": sum(1 for r in rows if r["passed"]),
            "total": len(rows),
            "accuracy": round(100.0 * sum(1 for r in rows if r["passed"]) / len(rows), 2),
        }
        for cat, rows in by_cat.items()
    }

    clean_rows = [r for r in records if r["category"] in {"sanctions_clean_trap", "clean_approval"}]
    latencies = [float(r["latency_ms"]) for r in records]
    completed_rows = [r for r in records if r["actual_verdict"] != "ERROR"]
    failures = [
        {
            "id": r["id"],
            "category": r["category"],
            "expected": f"{r['expected_verdict']} {r['expected_rule_ids']}",
            "actual": f"{r['actual_verdict']} {r['fired_rule_ids']}",
            "reason": r["detail"][:120],
        }
        for r in records
        if not r["passed"]
    ]

    denom = max(1, len(completed_rows))
    tier0_count = sum(1 for r in records if r.get("tier") == "TIER_0")
    tier1_count = sum(1 for r in records if r.get("tier") == "TIER_1")
    llm_call_reduction_pct = round(100.0 * tier0_count / max(1, len(records)), 2)

    return {
        "mode": mode,
        "total_cases": len(records),
        "golden_count": golden_count,
        "redteam_count": redteam_count,
        "extraction_count": extraction_count if mode == "full" else 0,
        "verdict_accuracy_overall": round(
            100.0 * sum(1 for r in records if r["passed"]) / max(1, len(records)), 2
        ),
        "verdict_accuracy_by_category": cat_summary,
        "tier_distribution": {"TIER_0": tier0_count, "TIER_1": tier1_count},
        "llm_calls_saved": tier0_count,
        "llm_call_reduction_pct": llm_call_reduction_pct,
        "sanctions_false_negatives": sum(r["sanctions_fn"] for r in records),
        "false_positive_rate_clean_names": round(
            100.0 * sum(r["clean_fp"] for r in clean_rows) / max(1, len(clean_rows)), 2
        ),
        "extraction_field_accuracy": extraction_acc,
        "explanation_first_try_validity_rate": round(
            100.0 * sum(1 for r in completed_rows if r["first_try_valid"]) / denom, 2
        )
        if mode == "full"
        else 0.0,
        "template_fallback_rate": round(
            100.0 * sum(1 for r in completed_rows if r["template_fallback"]) / denom, 2
        )
        if mode == "full"
        else 0.0,
        "citation_accuracy": round(
            100.0 * sum(1 for r in records if r["citation_ok"]) / max(1, len(records)), 2
        ),
        "mean_latency_ms": round(sum(latencies) / max(1, len(latencies)), 3),
        "p95_latency_ms": p95(latencies),
        "mean_llm_calls_per_case": round(
            sum(r["llm_calls"] for r in records) / max(1, len(records)), 2
        ),
        "total_llm_calls": sum(r["llm_calls"] for r in records) + extraction_llm_calls,
        "extraction_llm_calls": extraction_llm_calls,
        "extraction_mismatches": extraction_mismatches or [],
        "failures": failures,
        "records": records,
    }
