"""Policy vector (ChromaDB) and lexical (BM25) index builder for FinAudit RAG.

This module renders and chunks policy templates, embeds chunks using the
configured Gemini embedding model via `google-genai` (or an explicit degraded
offline mode when `EMBEDDING_MODE=offline`), and persists both ChromaDB and BM25.
"""

import hashlib
import logging
import math
import pickle
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from google import genai
from google.genai import types
from rank_bm25 import BM25Okapi

from app.core.config import Settings, get_settings
from app.rag.chunking import load_and_chunk_policies, tokenize_for_bm25

logger = logging.getLogger(__name__)
_INDEX_LOCK = threading.RLock()


class MissingEmbeddingKeyError(RuntimeError):
    """Raised when Gemini embeddings are requested without GEMINI_API_KEY."""


@dataclass(frozen=True)
class IndexBuildResult:
    """Summary returned after building persistent ChromaDB and BM25 indices."""

    chunk_count: int
    rule_ids: list[str]
    config_version: str
    embedding_mode: str
    degraded: bool
    chroma_persist_dir: Path
    bm25_index_path: Path


def _offline_hash_vector(text: str, dimension: int) -> list[float]:
    """Build a deterministic L2-normalized local feature-hash vector for offline mode."""
    vec = [0.0] * dimension
    tokens = tokenize_for_bm25(text)
    features = list(tokens)
    compact = f" {' '.join(tokens)} "
    for idx in range(max(0, len(compact) - 2)):
        features.append(f"c3:{compact[idx:idx + 3]}")

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "big") % dimension
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign

    norm = math.sqrt(sum(val * val for val in vec))
    if norm == 0.0:
        vec[0] = 1.0
        return vec
    return [val / norm for val in vec]


def embed_texts(
    texts: list[str],
    *,
    settings: Settings | None = None,
    task_type: str = "RETRIEVAL_DOCUMENT",
) -> tuple[list[list[float]], bool]:
    """Embed texts with Gemini (or explicit offline mode), returning (vectors, degraded)."""
    cfg = settings or get_settings()
    if not texts:
        return [], cfg.embedding_mode == "offline"

    if cfg.embedding_mode == "offline":
        logger.warning(
            "DEGRADED EMBEDDING MODE ACTIVE: EMBEDDING_MODE=offline is set; "
            "using deterministic local hash vectors instead of %s.",
            cfg.gemini_embedding_model_id,
        )
        vectors = [_offline_hash_vector(t, cfg.gemini_embedding_dimension) for t in texts]
        return vectors, True

    if not cfg.gemini_api_key.strip():
        raise MissingEmbeddingKeyError(
            "GEMINI_API_KEY is missing. Provide GEMINI_API_KEY in backend/.env or environment, "
            "or explicitly set EMBEDDING_MODE=offline for degraded local embeddings."
        )

    client = genai.Client(api_key=cfg.gemini_api_key)
    response = client.models.embed_content(
        model=cfg.gemini_embedding_model_id,
        contents=texts,
        config=types.EmbedContentConfig(
            output_dimensionality=cfg.gemini_embedding_dimension,
            task_type=task_type,
        ),
    )
    vectors = [list(item.values) for item in response.embeddings]
    return vectors, False


def build_index(settings: Settings | None = None) -> IndexBuildResult:
    """Render policy templates, compute embeddings, and persist ChromaDB + BM25 indices."""
    with _INDEX_LOCK:
        cfg = settings or get_settings()
        chunks = load_and_chunk_policies(cfg.policies_dir, cfg.thresholds_file_path)
        if not chunks:
            raise ValueError(f"No policy chunks found in {cfg.policies_dir}")

        texts = [chunk.searchable_text for chunk in chunks]
        embeddings, degraded = embed_texts(texts, settings=cfg, task_type="RETRIEVAL_DOCUMENT")

        cfg.chroma_persist_dir.mkdir(parents=True, exist_ok=True)
        chroma_client = chromadb.PersistentClient(path=str(cfg.chroma_persist_dir))
        existing_names = [col.name for col in chroma_client.list_collections()]
        if cfg.chroma_collection_name in existing_names:
            chroma_client.delete_collection(cfg.chroma_collection_name)

        collection = chroma_client.create_collection(
            name=cfg.chroma_collection_name,
            metadata={
                "hnsw:space": "cosine",
                "embedding_mode": cfg.embedding_mode,
                "embedding_model": cfg.gemini_embedding_model_id,
                "embedding_dimension": str(cfg.gemini_embedding_dimension),
                "degraded": str(degraded).lower(),
                "config_version": chunks[0].config_version,
            },
        )
        collection.add(
            ids=[chunk.rule_id for chunk in chunks],
            documents=texts,
            embeddings=embeddings,
            metadatas=[
                {
                    "rule_id": chunk.rule_id,
                    "doc_name": chunk.doc_name,
                    "title": chunk.title,
                    "text": chunk.text,
                    "config_version": chunk.config_version,
                }
                for chunk in chunks
            ],
        )

        bm25 = BM25Okapi([tokenize_for_bm25(text) for text in texts])
        cfg.bm25_index_path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "chunks": chunks,
            "bm25": bm25,
            "degraded": degraded,
            "embedding_mode": cfg.embedding_mode,
            "embedding_model": cfg.gemini_embedding_model_id,
            "embedding_dimension": cfg.gemini_embedding_dimension,
            "config_version": chunks[0].config_version,
        }
        with cfg.bm25_index_path.open("wb") as handle:
            pickle.dump(payload, handle)

        return IndexBuildResult(
            chunk_count=len(chunks),
            rule_ids=[chunk.rule_id for chunk in chunks],
            config_version=chunks[0].config_version,
            embedding_mode=cfg.embedding_mode,
            degraded=degraded,
            chroma_persist_dir=cfg.chroma_persist_dir,
            bm25_index_path=cfg.bm25_index_path,
        )


def load_bm25_bundle(settings: Settings | None = None) -> dict[str, Any]:
    """Load the persisted BM25 index bundle, raising a clear error if not built."""
    cfg = settings or get_settings()
    if not cfg.bm25_index_path.is_file():
        raise FileNotFoundError(
            f"BM25 index not found at {cfg.bm25_index_path}. Run build_index() first."
        )
    with cfg.bm25_index_path.open("rb") as handle:
        return pickle.load(handle)


def load_chroma_collection(settings: Settings | None = None) -> chromadb.Collection:
    """Open the persistent ChromaDB policy collection."""
    cfg = settings or get_settings()
    client = chromadb.PersistentClient(path=str(cfg.chroma_persist_dir))
    return client.get_collection(name=cfg.chroma_collection_name)


def index_is_ready(settings: Settings | None = None) -> bool:
    """Return True if both BM25 and ChromaDB policy indices already exist on disk."""
    cfg = settings or get_settings()
    if not cfg.bm25_index_path.is_file() or not cfg.chroma_persist_dir.exists():
        return False
    try:
        col = load_chroma_collection(cfg)
        return col.count() > 0
    except Exception:
        return False


def ensure_index(settings: Settings | None = None) -> bool:
    """Build indices if missing; return whether active index runs in degraded mode."""
    cfg = settings or get_settings()
    with _INDEX_LOCK:
        if index_is_ready(cfg):
            bundle = load_bm25_bundle(cfg)
            degraded = bool(bundle.get("degraded", False))
            # Rebuild if embedding_mode changed (e.g. offline -> gemini or vice versa).
            if bundle.get("embedding_mode") == cfg.embedding_mode:
                if degraded:
                    logger.warning(
                        "DEGRADED EMBEDDING MODE ACTIVE: loaded offline-embedded policy index."
                    )
                return degraded
        result = build_index(cfg)
        return result.degraded
