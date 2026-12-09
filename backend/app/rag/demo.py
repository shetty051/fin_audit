"""CLI demo comparing BM25-only, dense-only, and hybrid+FlashRank policy rankings.

Run from `backend/` as:
`python -m app.rag.demo "what is the annual outward remittance cap?"`
"""

import argparse
import sys

from app.rag.indexing import MissingEmbeddingKeyError
from app.rag.retrieval import SearchHit, bm25_search, dense_search, hybrid_search


def _fmt_cell(hit: SearchHit | None, kind: str) -> str:
    """Format a compact cell for the side-by-side comparison table."""
    if hit is None:
        return "-"
    if kind == "bm25":
        return f"{hit.rule_id} ({hit.bm25_score:.3f})"
    if kind == "dense":
        return f"{hit.rule_id} ({hit.dense_score:.3f})"
    return f"{hit.rule_id} (rrf={hit.rrf_score:.4f}, rr={hit.rerank_score:.4f})"


def format_comparison_table(
    query: str,
    bm25_hits: list[SearchHit],
    dense_hits: list[SearchHit],
    hybrid_hits: list[SearchHit],
) -> str:
    """Render BM25, dense, and hybrid rankings side by side as readable text."""
    rows = max(len(bm25_hits), len(dense_hits), len(hybrid_hits))
    degraded = any(h.degraded for h in (bm25_hits + dense_hits + hybrid_hits))

    lines = [f'Query: "{query}"']
    if degraded:
        lines.append("Mode: DEGRADED (EMBEDDING_MODE=offline local hash vectors; FlashRank active)")
    else:
        lines.append("Mode: Gemini Embeddings + ChromaDB + BM25 + RRF(k=60) + FlashRank")

    header = (
        f"{'Rank':<5} | {'BM25-only':<22} | {'Dense-only':<22} | "
        f"{'Hybrid (RRF + FlashRank)':<34}"
    )
    lines.append("-" * len(header))
    lines.append(header)
    lines.append("-" * len(header))

    for idx in range(rows):
        b = bm25_hits[idx] if idx < len(bm25_hits) else None
        d = dense_hits[idx] if idx < len(dense_hits) else None
        h = hybrid_hits[idx] if idx < len(hybrid_hits) else None
        lines.append(
            f"{idx + 1:<5} | {_fmt_cell(b, 'bm25'):<22} | "
            f"{_fmt_cell(d, 'dense'):<22} | {_fmt_cell(h, 'hybrid'):<34}"
        )

    if hybrid_hits:
        top = hybrid_hits[0]
        snippet = top.text.replace("\n", " ")[:180].strip()
        lines.append("")
        lines.append(f"Top Hybrid Match: {top.rule_id} ({top.doc} - {top.title})")
        lines.append(f"  Ranks -> BM25={top.bm25_rank}, Dense={top.dense_rank}")
        lines.append(f"  Snippet: {snippet}...")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Run BM25, dense, and hybrid retrieval for a query and print side-by-side results."""
    parser = argparse.ArgumentParser(description="Compare FinAudit RAG retrieval methods.")
    parser.add_argument("query", help="Compliance policy search query.")
    parser.add_argument("--k", type=int, default=5, help="Number of top rows to display.")
    args = parser.parse_args(argv)

    try:
        bm25_hits = bm25_search(args.query, k=args.k)
        dense_hits = dense_search(args.query, k=args.k)
        hybrid_hits = hybrid_search(args.query, k=args.k)
    except MissingEmbeddingKeyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(format_comparison_table(args.query, bm25_hits, dense_hits, hybrid_hits))
    return 0


if __name__ == "__main__":
    sys.exit(main())
