"""Retrieval evaluation harness measuring hit@1, hit@3, and hit@5 across RAG methods.

Run from the repository root (`C:\\dev\\finAudit`) as:
`.\backend\\.venv\\Scripts\\python.exe -m evals.retrieval`
Computes BM25, dense, and hybrid+FlashRank metrics on `evals/retrieval_queries.jsonl`
and writes an honest report to `evals/retrieval_report.md`.
"""

import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.rag.indexing import MissingEmbeddingKeyError, ensure_index  # noqa: E402
from app.rag.retrieval import bm25_search, dense_search, hybrid_search  # noqa: E402

QUERIES_PATH = REPO_ROOT / "evals" / "retrieval_queries.jsonl"
REPORT_PATH = REPO_ROOT / "evals" / "retrieval_report.md"


@dataclass(frozen=True)
class QueryCase:
    """Single labelled retrieval evaluation query."""

    query_id: str
    category: str
    query: str
    expected_rule_id: str


@dataclass(frozen=True)
class QueryOutcome:
    """Ranked outcomes for one evaluation query across all three retrievers."""

    case: QueryCase
    bm25_top: list[str]
    dense_top: list[str]
    hybrid_top: list[str]


def load_queries(path: Path = QUERIES_PATH) -> list[QueryCase]:
    """Load labelled retrieval queries from a JSONL file."""
    cases: list[QueryCase] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        cases.append(
            QueryCase(
                query_id=str(row["id"]),
                category=str(row["category"]),
                query=str(row["query"]),
                expected_rule_id=str(row["expected_rule_id"]),
            )
        )
    return cases


def _hit_at_k(ranked_ids: list[str], expected: str, k: int) -> int:
    return 1 if expected in ranked_ids[:k] else 0


def compute_metrics(outcomes: list[QueryOutcome], method: str) -> dict[str, float]:
    """Compute hit@1, hit@3, and hit@5 percentages for a retrieval method."""
    total = len(outcomes)
    if total == 0:
        return {"hit@1": 0.0, "hit@3": 0.0, "hit@5": 0.0}

    attr = f"{method}_top"
    h1 = sum(_hit_at_k(getattr(o, attr), o.case.expected_rule_id, 1) for o in outcomes)
    h3 = sum(_hit_at_k(getattr(o, attr), o.case.expected_rule_id, 3) for o in outcomes)
    h5 = sum(_hit_at_k(getattr(o, attr), o.case.expected_rule_id, 5) for o in outcomes)
    return {
        "hit@1": round(100.0 * h1 / total, 1),
        "hit@3": round(100.0 * h3 / total, 1),
        "hit@5": round(100.0 * h5 / total, 1),
    }


def _format_row(label: str, metrics: dict[str, float]) -> str:
    return (
        f"| {label} | {metrics['hit@1']:.1f}% | "
        f"{metrics['hit@3']:.1f}% | {metrics['hit@5']:.1f}% |"
    )


def _format_report(outcomes: list[QueryOutcome], degraded: bool) -> str:
    settings = get_settings()
    timestamp = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    dim = settings.gemini_embedding_dimension
    if degraded:
        mode_label = f"OFFLINE DEGRADED (`EMBEDDING_MODE=offline`, hash dim={dim})"
    else:
        mode_label = f"GEMINI (`{settings.gemini_embedding_model_id}`, dim={dim})"

    bm25_m = compute_metrics(outcomes, "bm25")
    dense_m = compute_metrics(outcomes, "dense")
    hybrid_m = compute_metrics(outcomes, "hybrid")

    lines = [
        "# FinAudit Retrieval Evaluation Report",
        "",
        f"- **Generated:** {timestamp}",
        f"- **Queries:** {len(outcomes)} (`evals/retrieval_queries.jsonl`)",
        f"- **Embedding Mode:** {mode_label}",
        (
            f"- **Reranker:** FlashRank (`{settings.flashrank_model_name}`, "
            f"RRF `k={settings.rag_rrf_k}`)"
        ),
        "",
        "## Overall Metrics",
        "",
        "| Method | hit@1 | hit@3 | hit@5 |",
        "| --- | ---: | ---: | ---: |",
        _format_row("BM25-only", bm25_m),
        _format_row("Dense-only", dense_m),
        _format_row("Hybrid (RRF + FlashRank)", hybrid_m),
        "",
        "## Category Breakdown (hit@1 / hit@3 / hit@5)",
        "",
        "| Category | Count | BM25-only | Dense-only | Hybrid (RRF + FlashRank) |",
        "| --- | ---: | --- | --- | --- |",
    ]

    by_cat: dict[str, list[QueryOutcome]] = defaultdict(list)
    for outcome in outcomes:
        by_cat[outcome.case.category].append(outcome)

    for cat in ("exact", "paraphrased", "tricky"):
        cat_outcomes = by_cat.get(cat, [])
        cb = compute_metrics(cat_outcomes, "bm25")
        cd = compute_metrics(cat_outcomes, "dense")
        ch = compute_metrics(cat_outcomes, "hybrid")
        lines.append(
            f"| {cat} | {len(cat_outcomes)} | "
            f"{cb['hit@1']:.1f}% / {cb['hit@3']:.1f}% / {cb['hit@5']:.1f}% | "
            f"{cd['hit@1']:.1f}% / {cd['hit@3']:.1f}% / {cd['hit@5']:.1f}% | "
            f"{ch['hit@1']:.1f}% / {ch['hit@3']:.1f}% / {ch['hit@5']:.1f}% |"
        )

    misses = [
        o for o in outcomes if o.hybrid_top[:1] != [o.case.expected_rule_id]
        or o.bm25_top[:1] != [o.case.expected_rule_id]
        or o.dense_top[:1] != [o.case.expected_rule_id]
    ]
    lines.extend(["", "## Honest Observations & Per-Query Disagreements (Top-1)", ""])
    if not misses:
        lines.append("All three methods achieved 100.0% hit@1 on every query in this run.")
    else:
        lines.append(
            "| ID | Category | Expected | BM25 #1 | Dense #1 | Hybrid #1 | Query |"
        )
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for o in misses:
            b1 = o.bm25_top[0] if o.bm25_top else "-"
            d1 = o.dense_top[0] if o.dense_top else "-"
            h1 = o.hybrid_top[0] if o.hybrid_top else "-"
            lines.append(
                f"| {o.case.query_id} | {o.case.category} | {o.case.expected_rule_id} | "
                f"{b1} | {d1} | {h1} | {o.case.query} |"
            )

    lines.append("")
    return "\n".join(lines)


def run_evaluation(
    queries_path: Path = QUERIES_PATH,
    report_path: Path = REPORT_PATH,
) -> tuple[dict[str, dict[str, float]], bool]:
    """Run all queries across BM25, dense, and hybrid retrieval and write the report."""
    settings = get_settings()
    degraded = ensure_index(settings)
    cases = load_queries(queries_path)

    outcomes: list[QueryOutcome] = []
    for case in cases:
        bm25_ids = [hit.rule_id for hit in bm25_search(case.query, k=5, settings=settings)]
        dense_ids = [hit.rule_id for hit in dense_search(case.query, k=5, settings=settings)]
        hybrid_ids = [hit.rule_id for hit in hybrid_search(case.query, k=5, settings=settings)]
        outcomes.append(
            QueryOutcome(
                case=case,
                bm25_top=bm25_ids,
                dense_top=dense_ids,
                hybrid_top=hybrid_ids,
            )
        )

    summary = {
        "bm25": compute_metrics(outcomes, "bm25"),
        "dense": compute_metrics(outcomes, "dense"),
        "hybrid": compute_metrics(outcomes, "hybrid"),
    }
    report_text = _format_report(outcomes, degraded=degraded)
    report_path.write_text(report_text, encoding="utf-8")
    return summary, degraded


def main() -> int:
    """CLI entrypoint for `python -m evals.retrieval`."""
    try:
        summary, degraded = run_evaluation()
    except MissingEmbeddingKeyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Degraded mode: {degraded}")
    for method, metrics in summary.items():
        print(
            f"{method:<8} hit@1={metrics['hit@1']:>5.1f}%  "
            f"hit@3={metrics['hit@3']:>5.1f}%  hit@5={metrics['hit@5']:>5.1f}%"
        )
    print(f"Wrote report to {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
