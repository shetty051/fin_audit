"""Hybrid policy retrieval: BM25, Chroma dense search, RRF fusion, and FlashRank reranking.

This module exposes `bm25_search()`, `dense_search()`, `hybrid_search()` (merging
lexical and dense rankings via Reciprocal Rank Fusion k=60 and reranking to top 5
with FlashRank `ms-marco-MiniLM`), and `get_rule()` for exact rule-ID lookup.
"""

from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from flashrank import Ranker, RerankRequest

from app.core.config import Settings, get_settings
from app.rag.chunking import PolicyChunk, load_and_chunk_policies, tokenize_for_bm25
from app.rag.indexing import (
    embed_texts,
    ensure_index,
    load_bm25_bundle,
    load_chroma_collection,
)


@dataclass(frozen=True)
class SearchHit:
    """Retrieved policy rule chunk with per-method ranks and scores."""

    rule_id: str
    doc: str
    title: str
    text: str
    bm25_rank: int | None = None
    bm25_score: float | None = None
    dense_rank: int | None = None
    dense_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None
    degraded: bool = False


@lru_cache(maxsize=2)
def _get_ranker(model_name: str, cache_dir: str) -> Ranker:
    """Cache the FlashRank ONNX cross-encoder across repeated retrieval queries."""
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    return Ranker(model_name=model_name, cache_dir=cache_dir)


def bm25_search(
    query: str,
    k: int = 10,
    *,
    settings: Settings | None = None,
) -> list[SearchHit]:
    """Run lexical BM25 retrieval over rendered policy rule chunks."""
    cfg = settings or get_settings()
    degraded = ensure_index(cfg)
    bundle = load_bm25_bundle(cfg)
    chunks: list[PolicyChunk] = bundle["chunks"]
    bm25 = bundle["bm25"]

    scores = bm25.get_scores(tokenize_for_bm25(query))
    ranked_indices = sorted(range(len(chunks)), key=lambda idx: (-float(scores[idx]), idx))[:k]

    hits: list[SearchHit] = []
    for rank, idx in enumerate(ranked_indices, start=1):
        chunk = chunks[idx]
        hits.append(
            SearchHit(
                rule_id=chunk.rule_id,
                doc=chunk.doc_name,
                title=chunk.title,
                text=chunk.text,
                bm25_rank=rank,
                bm25_score=round(float(scores[idx]), 6),
                degraded=degraded,
            )
        )
    return hits


def dense_search(
    query: str,
    k: int = 10,
    *,
    settings: Settings | None = None,
) -> list[SearchHit]:
    """Run dense vector similarity search against the persistent ChromaDB collection."""
    cfg = settings or get_settings()
    degraded = ensure_index(cfg)
    collection = load_chroma_collection(cfg)
    total = collection.count()
    if total == 0:
        return []

    query_vecs, query_degraded = embed_texts([query], settings=cfg, task_type="RETRIEVAL_QUERY")
    is_degraded = degraded or query_degraded
    raw = collection.query(
        query_embeddings=query_vecs,
        n_results=min(k, total),
        include=["metadatas", "distances"],
    )

    metadatas = (raw.get("metadatas") or [[]])[0]
    distances = (raw.get("distances") or [[]])[0]

    hits: list[SearchHit] = []
    for rank, (meta, dist) in enumerate(zip(metadatas, distances, strict=True), start=1):
        similarity = round(1.0 - float(dist), 6)
        hits.append(
            SearchHit(
                rule_id=str(meta["rule_id"]),
                doc=str(meta["doc_name"]),
                title=str(meta["title"]),
                text=str(meta["text"]),
                dense_rank=rank,
                dense_score=similarity,
                degraded=is_degraded,
            )
        )
    return hits


def reciprocal_rank_fusion(
    bm25_hits: list[SearchHit],
    dense_hits: list[SearchHit],
    *,
    rrf_k: int = 60,
) -> list[SearchHit]:
    """Merge BM25 and dense search results using Reciprocal Rank Fusion."""
    merged: dict[str, SearchHit] = {}

    for hit in bm25_hits:
        rrf = 1.0 / (rrf_k + hit.bm25_rank) if hit.bm25_rank else 0.0
        merged[hit.rule_id] = replace(hit, rrf_score=round(rrf, 6))

    for hit in dense_hits:
        dense_rrf = 1.0 / (rrf_k + hit.dense_rank) if hit.dense_rank else 0.0
        existing = merged.get(hit.rule_id)
        if existing is None:
            merged[hit.rule_id] = replace(hit, rrf_score=round(dense_rrf, 6))
        else:
            combined_rrf = round((existing.rrf_score or 0.0) + dense_rrf, 6)
            merged[hit.rule_id] = replace(
                existing,
                dense_rank=hit.dense_rank,
                dense_score=hit.dense_score,
                rrf_score=combined_rrf,
                degraded=existing.degraded or hit.degraded,
            )

    return sorted(merged.values(), key=lambda h: (-(h.rrf_score or 0.0), h.rule_id))


def rerank_with_flashrank(
    query: str,
    candidates: list[SearchHit],
    *,
    top_n: int = 5,
    settings: Settings | None = None,
) -> list[SearchHit]:
    """Rerank fused candidates using FlashRank ms-marco-MiniLM and keep the top_n hits."""
    if not candidates:
        return []
    cfg = settings or get_settings()
    ranker = _get_ranker(cfg.flashrank_model_name, str(cfg.flashrank_cache_dir))

    passages = [
        {"id": hit.rule_id, "text": f"{hit.rule_id} {hit.title}\n\n{hit.text}"}
        for hit in candidates
    ]
    by_id = {hit.rule_id: hit for hit in candidates}
    reranked = ranker.rerank(RerankRequest(query=query, passages=passages))

    results: list[SearchHit] = []
    for item in reranked[:top_n]:
        hit = by_id[str(item["id"])]
        results.append(replace(hit, rerank_score=round(float(item["score"]), 6)))
    return results


def hybrid_search(
    query: str,
    k: int = 10,
    *,
    settings: Settings | None = None,
) -> list[SearchHit]:
    """Run BM25 + dense search, fuse with RRF (k=60), and rerank with FlashRank to top 5."""
    cfg = settings or get_settings()
    candidate_k = max(k, cfg.rag_top_k)
    bm25_hits = bm25_search(query, k=candidate_k, settings=cfg)
    dense_hits = dense_search(query, k=candidate_k, settings=cfg)
    fused = reciprocal_rank_fusion(bm25_hits, dense_hits, rrf_k=cfg.rag_rrf_k)
    top_n = min(k, cfg.rag_rerank_top_n)
    return rerank_with_flashrank(query, fused, top_n=top_n, settings=cfg)


def get_rule(rule_id: str, *, settings: Settings | None = None) -> SearchHit | None:
    """Return an exact policy rule chunk by rule_id (or None if not found)."""
    cfg = settings or get_settings()
    target = rule_id.strip().upper()
    chunks = load_and_chunk_policies(cfg.policies_dir, cfg.thresholds_file_path)
    for chunk in chunks:
        if chunk.rule_id.upper() == target:
            return SearchHit(
                rule_id=chunk.rule_id,
                doc=chunk.doc_name,
                title=chunk.title,
                text=chunk.text,
            )
    return None
