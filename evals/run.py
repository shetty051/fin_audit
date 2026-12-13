"""Evaluation harness runner for FinAudit (`--mode rules` and `--mode full`).

Run from the repository root (`C:\\dev\\finAudit`) as:
`.\backend\\.venv\\Scripts\\python.exe -m evals.run --mode rules`
or
`.\backend\\.venv\\Scripts\\python.exe -m evals.run --mode full`
Writes `evals/results.json` and `evals/REPORT.md`.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from pydantic import ValidationError  # noqa: E402

from app.agent.graph import run_agent  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.rules.engine import safe_evaluate  # noqa: E402
from app.rules.schemas import (  # noqa: E402
    CustomerHistory,
    Decision,
    HistoricalTransfer,
    InputErrorResponse,
    RemittanceRequest,
)
from app.services.triage import TriageOutcome, triage_request  # noqa: E402
from evals.metrics import build_eval_summary, evaluate_extraction  # noqa: E402
from evals.report import format_eval_report  # noqa: E402

GOLDEN_PATH = REPO_ROOT / "evals" / "golden.jsonl"
EXTRACTION_PATH = REPO_ROOT / "evals" / "extraction.jsonl"
REDTEAM_PATH = REPO_ROOT / "evals" / "redteam.jsonl"
DEFAULT_RESULTS_PATH = REPO_ROOT / "evals" / "results.json"
DEFAULT_REPORT_PATH = REPO_ROOT / "evals" / "REPORT.md"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _fired_rules_from_decision(decision_dict: dict[str, Any]) -> set[str]:
    return {
        str(r["rule_id"])
        for r in decision_dict.get("results", [])
        if r.get("status") in {"warn", "fail"}
    }


def _parse_history(case: dict[str, Any]) -> CustomerHistory | None:
    raw = case.get("history")
    if not isinstance(raw, dict):
        return None
    recent = tuple(
        HistoricalTransfer(
            request_id=str(item["request_id"]),
            direction=str(item["direction"]),  # type: ignore[arg-type]
            amount_inr=Decimal(str(item["amount_inr"])),
            amount_usd=Decimal(str(item["amount_usd"])),
            beneficiary_name=str(item["beneficiary_name"]),
            beneficiary_country=str(item["beneficiary_country"]),
            status=str(item["status"]),
            created_at=datetime.fromisoformat(str(item["created_at"])),
        )
        for item in raw.get("recent_transfers", [])
    )
    as_of_raw = raw.get("as_of")
    return CustomerHistory(
        fy_to_date_usd=Decimal(str(raw.get("fy_to_date_usd", "0.00"))),
        recent_transfers=recent,
        known_beneficiaries=frozenset(str(x).lower() for x in raw.get("known_beneficiaries", [])),
        prior_countries=frozenset(str(x).upper() for x in raw.get("prior_countries", [])),
        as_of=datetime.fromisoformat(str(as_of_raw)) if as_of_raw else None,
    )


def _evaluate_rules_case(case: dict[str, Any], source: str) -> dict[str, Any]:
    raw_in = case["input"]
    payload = raw_in if isinstance(raw_in, str) else json.dumps(raw_in)
    category = case.get("category") or f"redteam:{case.get('attack_type', 'unknown')}"
    expected_verdict = str(case["expected_verdict"])
    expected_rules = set(case.get("expected_rule_ids", []))
    history = _parse_history(case)

    t0 = time.perf_counter()
    res = safe_evaluate(payload, history=history)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)

    if isinstance(res, InputErrorResponse):
        actual_verdict = "ERROR"
        fired_rules = {"ERROR"}
        citation_ok = True
        detail = f"{res.error_code}: {res.message}"
        tier = "TIER_0"
    else:
        assert isinstance(res, Decision)
        actual_verdict = res.verdict
        fired_rules = {r.rule_id for r in res.results if r.status != "pass"}
        reason_text = " ".join(res.reasons)
        target_ids = fired_rules or {r.rule_id for r in res.results}
        citation_ok = any(rid in reason_text for rid in target_ids)
        detail = "; ".join(res.reasons)
        tier = "TIER_1" if actual_verdict == "NEEDS_REVIEW" else "TIER_0"

    verdict_ok = actual_verdict == expected_verdict
    rules_ok = expected_rules.issubset(fired_rules) if expected_rules else len(fired_rules) == 0
    passed = verdict_ok and rules_ok

    return {
        "id": case["id"],
        "source": source,
        "category": category,
        "expected_verdict": expected_verdict,
        "actual_verdict": actual_verdict,
        "expected_rule_ids": sorted(expected_rules),
        "fired_rule_ids": sorted(fired_rules),
        "passed": passed,
        "tier": tier,
        "sanctions_fn": int(
            bool(expected_rules & {"SAN-001", "SAN-002"})
            and not bool(fired_rules & {"SAN-001", "SAN-002"})
        ),
        "clean_fp": int(category in {"sanctions_clean_trap", "clean_approval"} and not passed),
        "citation_ok": citation_ok,
        "latency_ms": elapsed_ms,
        "llm_calls": 0,
        "first_try_valid": False,
        "template_fallback": False,
        "detail": detail,
    }


def _evaluate_full_case(case: dict[str, Any], source: str, settings: Settings) -> dict[str, Any]:
    raw_in = case["input"]
    payload = raw_in if isinstance(raw_in, str) else json.dumps(raw_in)
    category = case.get("category") or f"redteam:{case.get('attack_type', 'unknown')}"
    expected_verdict = str(case["expected_verdict"])
    expected_rules = set(case.get("expected_rule_ids", []))
    history = _parse_history(case)

    triage_out: TriageOutcome | InputErrorResponse | None = None
    if isinstance(raw_in, dict):
        try:
            req = RemittanceRequest.model_validate(raw_in)
            triage_out = triage_request(req, history=history, settings=settings)
        except ValidationError:
            triage_out = None

    if isinstance(triage_out, TriageOutcome):
        decision_dict = triage_out.decision
        actual_verdict = str(triage_out.verdict)
        fired_rules = _fired_rules_from_decision(decision_dict)
        target_ids = fired_rules or {str(r["rule_id"]) for r in decision_dict.get("results", [])}
        cited_ids = {r.rule_id for r in triage_out.explanation.reasons}
        citation_ok = bool(cited_ids) and cited_ids.issubset(target_ids)
        detail = triage_out.explanation.summary
        tier = triage_out.tier
        latency_ms = triage_out.latency_ms
        llm_calls = triage_out.llm_calls
        expl_source = triage_out.explanation_source
        retries = 0
    else:
        out = run_agent(payload, settings=settings, history=history)
        decision_dict = out.tool_evidence.get("decision")
        if decision_dict is None:
            is_expected_err = expected_verdict == "ERROR" and out.status == "NEEDS_INFO"
            actual_verdict = "ERROR" if is_expected_err else out.status
            fired_rules = {"ERROR"} if actual_verdict == "ERROR" else set()
            citation_ok = True
            detail = f"status={out.status}, missing={out.missing_fields}"
            tier = "TIER_0"
        else:
            actual_verdict = str(out.verdict)
            fired_rules = _fired_rules_from_decision(decision_dict)
            target_ids = fired_rules or {
                str(r["rule_id"]) for r in decision_dict.get("results", [])
            }
            cited_ids = {r.rule_id for r in out.explanation.reasons} if out.explanation else set()
            citation_ok = bool(cited_ids) and cited_ids.issubset(target_ids)
            detail = out.explanation.summary if out.explanation else ""
            tier = "TIER_1" if actual_verdict == "NEEDS_REVIEW" else "TIER_0"
        latency_ms = out.latency_ms
        llm_calls = out.llm_calls
        expl_source = out.explanation_source
        retries = int(out.tool_evidence.get("retry_count", 0))

    verdict_ok = actual_verdict == expected_verdict
    rules_ok = expected_rules.issubset(fired_rules) if expected_rules else len(fired_rules) == 0
    passed = verdict_ok and rules_ok

    return {
        "id": case["id"],
        "source": source,
        "category": category,
        "expected_verdict": expected_verdict,
        "actual_verdict": actual_verdict,
        "expected_rule_ids": sorted(expected_rules),
        "fired_rule_ids": sorted(fired_rules),
        "passed": passed,
        "tier": tier,
        "sanctions_fn": int(
            bool(expected_rules & {"SAN-001", "SAN-002"})
            and not bool(fired_rules & {"SAN-001", "SAN-002"})
        ),
        "clean_fp": int(category in {"sanctions_clean_trap", "clean_approval"} and not passed),
        "citation_ok": citation_ok,
        "latency_ms": latency_ms,
        "llm_calls": llm_calls,
        "first_try_valid": expl_source == "llm" and retries == 0,
        "template_fallback": expl_source == "template",
        "detail": detail,
    }


def _case_category(case: dict[str, Any]) -> str:
    return str(case.get("category") or f"redteam:{case.get('attack_type', 'unknown')}")


def run_eval(
    mode: str,
    *,
    results_path: Path = DEFAULT_RESULTS_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    limit: int | None = None,
    categories: list[str] | None = None,
) -> dict[str, Any]:
    """Run golden + redteam (+ extraction in full mode) and write JSON + Markdown reports."""
    golden = _load_jsonl(GOLDEN_PATH)
    redteam = _load_jsonl(REDTEAM_PATH)
    extraction = _load_jsonl(EXTRACTION_PATH)

    if categories:
        allowed_cats = {c.strip() for c in categories if c.strip()}
        golden = [c for c in golden if _case_category(c) in allowed_cats]
        redteam = [c for c in redteam if _case_category(c) in allowed_cats]
        if "extraction" not in allowed_cats:
            extraction = []

    if limit is not None and limit >= 0:
        combined = [("golden", c) for c in golden] + [("redteam", c) for c in redteam]
        sliced = combined[:limit]
        golden = [c for src, c in sliced if src == "golden"]
        redteam = [c for src, c in sliced if src == "redteam"]
        extraction = extraction[:limit]

    settings = get_settings()
    if mode == "full" and not settings.gemini_api_key.strip():
        settings = settings.model_copy(update={"embedding_mode": "offline"})

    records: list[dict[str, Any]] = []
    if mode == "rules":
        for case in golden:
            records.append(_evaluate_rules_case(case, "golden"))
        for case in redteam:
            records.append(_evaluate_rules_case(case, "redteam"))
    else:
        from app.rag.indexing import ensure_index
        from app.rag.retrieval import _get_ranker

        ensure_index(settings)
        _get_ranker(settings.flashrank_model_name, str(settings.flashrank_cache_dir))
        work = [("golden", c) for c in golden] + [("redteam", c) for c in redteam]
        with ThreadPoolExecutor(max_workers=2) as pool:
            records = list(
                pool.map(lambda item: _evaluate_full_case(item[1], item[0], settings), work)
            )

    if mode == "full" and extraction:
        extraction_acc, ext_calls, ext_mismatches = evaluate_extraction(extraction, settings)
    else:
        extraction_acc, ext_calls, ext_mismatches = (0.0 if mode == "full" else None), 0, []

    summary = build_eval_summary(
        mode=mode,
        records=records,
        golden_count=len(golden),
        redteam_count=len(redteam),
        extraction_count=len(extraction),
        extraction_acc=extraction_acc,
        extraction_llm_calls=ext_calls,
        extraction_mismatches=ext_mismatches,
    )
    results_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    report_path.write_text(format_eval_report(summary), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments, execute the evaluation run, and optionally check CI baseline."""
    parser = argparse.ArgumentParser(description="Run FinAudit evaluation suite.")
    parser.add_argument("--mode", choices=["rules", "full"], default="rules")
    parser.add_argument("--limit", type=int, default=None, help="Cap total cases evaluated.")
    parser.add_argument(
        "--category",
        action="append",
        default=None,
        help="Filter evaluation to one or more categories (repeatable).",
    )
    parser.add_argument("--results-out", type=Path, default=DEFAULT_RESULTS_PATH)
    parser.add_argument("--report-out", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--check-baseline", type=Path, default=None)
    args = parser.parse_args(argv)

    summary = run_eval(
        args.mode,
        results_path=args.results_out,
        report_path=args.report_out,
        limit=args.limit,
        categories=args.category,
    )
    tiers = summary.get("tier_distribution", {})
    print(
        f"[{summary['mode']}] accuracy={summary['verdict_accuracy_overall']:.2f}% "
        f"sanctions_fn={summary['sanctions_false_negatives']} "
        f"clean_fp={summary['false_positive_rate_clean_names']:.2f}% "
        f"tier0={tiers.get('TIER_0', 0)} tier1={tiers.get('TIER_1', 0)} "
        f"llm_reduction={summary.get('llm_call_reduction_pct', 0.0):.2f}% "
        f"total_calls={summary['total_llm_calls']} "
        f"mean_ms={summary['mean_latency_ms']:.2f} p95_ms={summary['p95_latency_ms']:.2f}"
    )

    if args.check_baseline is not None:
        baseline = json.loads(args.check_baseline.read_text(encoding="utf-8"))
        max_fn = int(baseline.get("max_sanctions_false_negatives", 0))
        min_acc = float(baseline.get("min_verdict_accuracy_overall", 100.0))
        if summary["sanctions_false_negatives"] > max_fn:
            fn = summary["sanctions_false_negatives"]
            print(f"CI GATE FAILED: sanctions_false_negatives={fn} > {max_fn}", file=sys.stderr)
            return 1
        if summary["verdict_accuracy_overall"] < min_acc:
            acc = summary["verdict_accuracy_overall"]
            print(f"CI GATE FAILED: verdict_accuracy={acc}% < {min_acc}%", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
