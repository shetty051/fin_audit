"""Tests for RAG indexing, offline/Gemini embedding guards, hybrid RRF+FlashRank, and demo CLI."""

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import BACKEND_DIR, Settings
from app.rag import demo as rag_demo
from app.rag.indexing import MissingEmbeddingKeyError, build_index, embed_texts
from app.rag.retrieval import (
    SearchHit,
    bm25_search,
    dense_search,
    get_rule,
    hybrid_search,
    reciprocal_rank_fusion,
)


def _offline_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        embedding_mode="offline",
        gemini_api_key="",
        chroma_persist_dir=tmp_path / "chroma",
        bm25_index_path=tmp_path / "bm25_index.pkl",
        flashrank_cache_dir=BACKEND_DIR / "data" / "flashrank_cache",
    )


def test_missing_api_key_fails_loudly_without_silent_fallback(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        embedding_mode="gemini",
        gemini_api_key="",
        chroma_persist_dir=tmp_path / "chroma",
        bm25_index_path=tmp_path / "bm25_index.pkl",
    )
    with pytest.raises(MissingEmbeddingKeyError, match="GEMINI_API_KEY is missing"):
        build_index(settings)


def test_offline_mode_logs_loud_warning_and_exposes_degraded_flag(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = _offline_settings(tmp_path)
    with caplog.at_level(logging.WARNING):
        result = build_index(settings)

    assert result.degraded is True
    assert result.embedding_mode == "offline"
    assert result.chunk_count == 11
    assert "DEGRADED EMBEDDING MODE ACTIVE" in caplog.text


def test_gemini_embed_texts_passes_model_and_fixed_dimension(monkeypatch) -> None:
    captured: dict = {}

    class FakeModels:
        def embed_content(self, *, model, contents, config):
            captured["model"] = model
            captured["contents"] = contents
            captured["dimension"] = config.output_dimensionality
            captured["task_type"] = config.task_type
            return SimpleNamespace(
                embeddings=[
                    SimpleNamespace(values=[0.1] * config.output_dimensionality)
                    for _ in contents
                ]
            )

    class FakeClient:
        def __init__(self, *, api_key: str):
            captured["api_key"] = api_key
            self.models = FakeModels()

    monkeypatch.setattr("app.rag.indexing.genai.Client", FakeClient)
    settings = Settings(
        _env_file=None,
        embedding_mode="gemini",
        gemini_api_key="test-key-not-real",
        gemini_embedding_model_id="gemini-embedding-001",
        gemini_embedding_dimension=768,
    )
    vectors, degraded = embed_texts(
        ["annual limit"], settings=settings, task_type="RETRIEVAL_QUERY"
    )

    assert degraded is False
    assert len(vectors) == 1 and len(vectors[0]) == 768
    assert captured["model"] == "gemini-embedding-001"
    assert captured["dimension"] == 768
    assert captured["task_type"] == "RETRIEVAL_QUERY"


def test_get_rule_exact_lookup() -> None:
    hit = get_rule("lim-001")
    assert hit is not None
    assert hit.rule_id == "LIM-001"
    assert hit.doc == "Outward_Remittance_Limits.md"
    assert "USD 250,000.00" in hit.text
    assert get_rule("DOES-NOT-EXIST") is None


def test_reciprocal_rank_fusion_merges_ranks_with_k60() -> None:
    bm25_hits = [
        SearchHit(rule_id="LIM-001", doc="a.md", title="A", text="t", bm25_rank=1, bm25_score=5.0),
        SearchHit(rule_id="KYC-001", doc="b.md", title="B", text="t", bm25_rank=2, bm25_score=3.0),
    ]
    dense_hits = [
        SearchHit(
            rule_id="KYC-001", doc="b.md", title="B", text="t", dense_rank=1, dense_score=0.9
        ),
        SearchHit(
            rule_id="LIM-001", doc="a.md", title="A", text="t", dense_rank=3, dense_score=0.7
        ),
    ]
    fused = reciprocal_rank_fusion(bm25_hits, dense_hits, rrf_k=60)
    assert [h.rule_id for h in fused] == ["KYC-001", "LIM-001"]
    assert fused[0].rrf_score == pytest.approx((1 / 62) + (1 / 61), abs=1e-5)


def test_hybrid_search_returns_per_method_ranks_and_flashrank_scores(tmp_path: Path) -> None:
    settings = _offline_settings(tmp_path)
    build_index(settings)

    bm25_hits = bm25_search("annual outward limit USD", k=5, settings=settings)
    dense_hits = dense_search("annual outward limit USD", k=5, settings=settings)
    hybrid_hits = hybrid_search("annual outward limit USD", k=5, settings=settings)

    assert len(bm25_hits) == 5
    assert len(dense_hits) == 5
    assert len(hybrid_hits) == 5
    assert hybrid_hits[0].rule_id == "LIM-001"
    assert hybrid_hits[0].degraded is True
    assert hybrid_hits[0].bm25_rank is not None
    assert hybrid_hits[0].dense_rank is not None
    assert hybrid_hits[0].rrf_score is not None
    assert hybrid_hits[0].rerank_score is not None


def test_demo_cli_prints_side_by_side_and_fails_cleanly_without_key(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    settings = _offline_settings(tmp_path)
    monkeypatch.setattr(
        rag_demo, "bm25_search", lambda q, k=5: bm25_search(q, k=k, settings=settings)
    )
    monkeypatch.setattr(
        rag_demo, "dense_search", lambda q, k=5: dense_search(q, k=k, settings=settings)
    )
    monkeypatch.setattr(
        rag_demo, "hybrid_search", lambda q, k=5: hybrid_search(q, k=k, settings=settings)
    )

    code = rag_demo.main(["annual outward limit"])
    out = capsys.readouterr().out
    assert code == 0
    assert "BM25-only" in out and "Dense-only" in out and "Hybrid (RRF + FlashRank)" in out
    assert "LIM-001" in out


def test_eval_queries_file_has_30_valid_labelled_cases() -> None:
    queries_path = BACKEND_DIR.parent / "evals" / "retrieval_queries.jsonl"
    raw_lines = queries_path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in raw_lines if line]
    assert len(rows) == 30
    valid_rules = {
        "LIM-001",
        "KYC-001",
        "PUR-001",
        "COR-001",
        "SAN-001",
        "SAN-002",
        "VEL-001",
        "STR-001",
    }
    assert all(row["expected_rule_id"] in valid_rules for row in rows)
