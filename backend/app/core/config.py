"""Centralized application configuration loaded from environment variables.

This module defines every path, Gemini model ID, threshold file path,
operational limit, and feature flag using Pydantic Settings so nothing is
hardcoded across application modules.
"""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings populated from environment variables and backend/.env."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application & API server
    app_name: str = Field(default="FinAudit", description="Service display name.")
    app_version: str = Field(default="0.1.0", description="Semantic version exposed by /healthz.")
    environment: str = Field(default="development", description="Runtime environment name.")
    log_level: str = Field(default="INFO", description="Root JSON log level.")
    api_host: str = Field(default="127.0.0.1", description="Bind host for Uvicorn.")
    api_port: int = Field(default=8000, ge=1, le=65535, description="Bind port for Uvicorn.")
    cors_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        description="Comma-separated list of allowed CORS origins.",
    )
    api_write_keys: str = Field(
        default="",
        description="Comma-separated X-API-Key values permitted for read and write endpoints.",
    )
    api_read_keys: str = Field(
        default="",
        description="Comma-separated X-API-Key values permitted for read-only GET endpoints.",
    )
    rate_limit_per_minute: int = Field(
        default=60,
        ge=1,
        description="Maximum HTTP requests allowed per API key inside one rate-limit window.",
    )
    rate_limit_window_seconds: int = Field(
        default=60,
        ge=1,
        description="Sliding window duration in seconds for per-key rate limiting.",
    )
    mcp_host: str = Field(default="127.0.0.1", description="Bind host for FastMCP HTTP server.")
    mcp_port: int = Field(default=8001, ge=1, le=65535, description="Bind port for FastMCP server.")

    # Filesystem & storage paths
    data_dir: Path = Field(
        default=BACKEND_DIR / "data",
        description="Base directory for local data files.",
    )
    config_dir: Path = Field(
        default=BACKEND_DIR / "data" / "config",
        description="Directory containing rule configuration and threshold files.",
    )
    policies_dir: Path = Field(
        default=BACKEND_DIR / "data" / "policies",
        description="Directory containing regulatory and internal policy documents.",
    )
    thresholds_file_path: Path = Field(
        default=BACKEND_DIR / "data" / "config" / "rules_v1.json",
        description="Path to the versioned compliance rules and thresholds JSON file.",
    )
    purpose_codes_file_path: Path = Field(
        default=BACKEND_DIR / "data" / "config" / "purpose_codes.json",
        description="Path to optional standalone purpose codes lookup file.",
    )
    sanctions_list_path: Path = Field(
        default=BACKEND_DIR / "data" / "sanctions_sample.csv",
        description="Path to the sanctions watchlist CSV file.",
    )
    sqlite_db_path: Path = Field(
        default=BACKEND_DIR / "data" / "finaudit.db",
        description="Path to the local SQLite database for transactions and audit logs.",
    )
    database_url: str = Field(
        default="",
        description="Optional SQLAlchemy DATABASE_URL override (defaults to sqlite_db_path).",
    )
    chroma_persist_dir: Path = Field(
        default=BACKEND_DIR / "data" / "chroma_data",
        description="Directory where Chroma vector embeddings are persisted.",
    )
    chroma_collection_name: str = Field(
        default="finaudit_policies",
        description="ChromaDB collection name for rendered policy rule chunks.",
    )
    bm25_index_path: Path = Field(
        default=BACKEND_DIR / "data" / "bm25_index.pkl",
        description="Path to the serialized BM25 lexical index and chunk metadata.",
    )
    flashrank_cache_dir: Path = Field(
        default=BACKEND_DIR / "data" / "flashrank_cache",
        description="Directory where FlashRank cross-encoder model files are cached.",
    )

    # Gemini API & model IDs (kept strictly in config)
    gemini_api_key: str = Field(
        default="",
        description="Google Gemini API key; leave blank in version control.",
    )
    gemini_model_id: str = Field(
        default="gemini-4-hydrogen",
        description="Primary Gemini model ID for reasoning and audit synthesis.",
    )
    gemini_embedding_model_id: str = Field(
        default="gemini-embedding-001",
        description="Gemini embedding model ID for policy vector indexing.",
    )
    gemini_embedding_dimension: int = Field(
        default=768,
        ge=64,
        le=3072,
        description="Fixed output embedding dimensionality passed to google-genai.",
    )
    embedding_mode: Literal["gemini", "offline"] = Field(
        default="gemini",
        description=(
            "Embedding mode ('gemini' requires GEMINI_API_KEY; "
            "'offline' enables explicit degraded mode)."
        ),
    )
    flashrank_model_name: str = Field(
        default="ms-marco-MiniLM-L-12-v2",
        description="FlashRank cross-encoder model name for policy reranking.",
    )
    llm_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        description="HTTP timeout in seconds for model inference calls.",
    )
    llm_max_retries: int = Field(
        default=2,
        ge=0,
        description="Maximum retry attempts for transient model API errors.",
    )
    llm_run_call_budget: int = Field(
        default=6,
        ge=1,
        description="Maximum Gemini LLM calls allowed per agent run.",
    )
    llm_daily_call_cap: int = Field(
        default=100,
        ge=0,
        description="Global daily Gemini generative call cap; 0 forces template degradation.",
    )
    agent_max_explain_retries: int = Field(
        default=2,
        ge=0,
        description="Maximum validation-to-explain retry loops before template fallback.",
    )

    # Compliance limits & RAG parameters
    base_currency: str = Field(
        default="INR",
        description="System base currency code for normalization and tier thresholds.",
    )
    annual_limit_usd: Decimal = Field(
        default=Decimal("250000.00"),
        gt=0,
        description="Annual outward remittance limit per customer (USD-denominated rule).",
    )
    structuring_lookback_days: int = Field(
        default=7,
        ge=1,
        description="Lookback window in days when checking for split transactions.",
    )
    structuring_window_threshold_inr: Decimal = Field(
        default=Decimal("850000.00"),
        gt=0,
        description="Cumulative threshold in INR used to flag potential structuring.",
    )
    velocity_window_hours: int = Field(
        default=24,
        ge=1,
        description="Rolling window in hours for transaction velocity checks.",
    )
    velocity_max_tx_count: int = Field(
        default=5,
        ge=1,
        description="Maximum allowed transfers within the velocity window.",
    )
    fuzzy_match_threshold: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        description="Minimum similarity score (0-1) to trigger a fuzzy sanctions hit.",
    )
    rag_top_k: int = Field(
        default=10,
        ge=1,
        description="Number of candidate chunks fetched per retriever before rank fusion.",
    )
    rag_rrf_k: int = Field(
        default=60,
        ge=1,
        description="Reciprocal Rank Fusion constant k.",
    )
    rag_rerank_top_n: int = Field(
        default=5,
        ge=1,
        description="Number of top policy chunks retained after FlashRank reranking.",
    )
    max_request_bytes: int = Field(
        default=1_048_576,
        ge=1024,
        description="Maximum accepted HTTP request payload size in bytes.",
    )
    batch_max_rows: int = Field(
        default=1000,
        ge=1,
        description="Maximum number of rows accepted by batch CSV processing.",
    )
    batch_concurrency: int = Field(
        default=4,
        ge=1,
        le=32,
        description="Bounded worker thread count for batch CSV processing.",
    )

    # Feature flags
    enable_rag: bool = Field(
        default=True,
        description="Enable policy retrieval via the hybrid RAG worker.",
    )
    enable_sanctions_screening: bool = Field(
        default=True,
        description="Enable deterministic and fuzzy sanctions watchlist screening.",
    )
    enable_llm_agent: bool = Field(
        default=True,
        description="Enable LangGraph agent synthesis for flagged transactions.",
    )
    enable_hash_chain_audit: bool = Field(
        default=True,
        description="Enable SHA-256 hash-chain sealing for audit log entries.",
    )
    enable_mcp_tools: bool = Field(
        default=False,
        description="Enable external MCP tool adapters for the investigation agent.",
    )

    @field_validator(
        "data_dir",
        "config_dir",
        "policies_dir",
        "thresholds_file_path",
        "purpose_codes_file_path",
        "sanctions_list_path",
        "sqlite_db_path",
        "chroma_persist_dir",
        "bm25_index_path",
        "flashrank_cache_dir",
        mode="after",
    )
    @classmethod
    def _resolve_relative_to_backend(cls, value: Path) -> Path:
        """Resolve relative env paths against BACKEND_DIR so CWD does not break lookups."""
        return value if value.is_absolute() else (BACKEND_DIR / value)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance for the current process."""
    return Settings()
