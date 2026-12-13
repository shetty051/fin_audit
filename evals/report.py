"""Markdown report formatting for the FinAudit evaluation harness."""

from datetime import UTC, datetime
from typing import Any


def format_eval_report(summary: dict[str, Any]) -> str:
    """Render evaluation metrics, category breakdown, and failure details to Markdown."""
    timestamp = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# FinAudit Evaluation Report",
        "",
        f"- **Generated:** {timestamp}",
        f"- **Mode:** `{summary['mode']}`",
        f"- **Total Cases:** {summary['total_cases']} "
        f"(golden={summary['golden_count']}, redteam={summary['redteam_count']}, "
        f"extraction={summary['extraction_count']})",
        "",
        "## Headline Metrics",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Verdict Accuracy (Overall) | {summary['verdict_accuracy_overall']:.2f}% |",
        f"| Sanctions False Negatives | {summary['sanctions_false_negatives']} |",
        f"| Clean-Name False Positive Rate | {summary['false_positive_rate_clean_names']:.2f}% |",
        f"| Citation Accuracy | {summary['citation_accuracy']:.2f}% |",
        f"| Mean Latency (ms) | {summary['mean_latency_ms']:.3f} |",
        f"| P95 Latency (ms) | {summary['p95_latency_ms']:.3f} |",
        f"| Mean LLM Calls / Case | {summary['mean_llm_calls_per_case']:.2f} |",
        f"| Total LLM Calls Spent | {summary.get('total_llm_calls', 0)} |",
    ]

    if summary["mode"] == "full":
        first_try = summary["explanation_first_try_validity_rate"]
        lines.extend(
            [
                f"| Extraction Field Accuracy | {summary['extraction_field_accuracy']:.2f}% |",
                f"| Explanation 1st-Try Validity | {first_try:.2f}% |",
                f"| Template Fallback Rate | {summary['template_fallback_rate']:.2f}% |",
            ]
        )

    lines.extend(
        [
            "",
            "## Verdict Accuracy by Category",
            "",
            "| Category | Passed | Total | Accuracy |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for cat, stats in sorted(summary["verdict_accuracy_by_category"].items()):
        lines.append(
            f"| {cat} | {stats['passed']} | {stats['total']} | {stats['accuracy']:.2f}% |"
        )

    failures = summary.get("failures", [])
    lines.extend(["", "## Failures", ""])
    if not failures:
        lines.append("No failures observed.")
    else:
        lines.append("| ID | Category | Expected | Actual | Reason |")
        lines.append("| --- | --- | --- | --- | --- |")
        for fail in failures:
            lines.append(
                f"| {fail['id']} | {fail['category']} | {fail['expected']} | "
                f"{fail['actual']} | {fail['reason']} |"
            )

    lines.append("")
    return "\n".join(lines)
