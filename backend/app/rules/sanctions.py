"""Deterministic name normalization and fuzzy sanctions watchlist screening.

This module normalizes individual and corporate names (Unicode diacritic
stripping, case folding, legal-suffix removal, and token sorting) and scores
them against the local sanctions CSV using RapidFuzz.
"""

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

from app.core.config import get_settings

_LEGAL_SUFFIXES = frozenset(
    {
        "ag",
        "co",
        "company",
        "corp",
        "corporation",
        "fze",
        "fzco",
        "gmbh",
        "inc",
        "incorporated",
        "limited",
        "llc",
        "llp",
        "lp",
        "ltd",
        "plc",
        "private",
        "pvt",
        "sa",
    }
)

# Map common Cyrillic/Greek confusable homoglyphs to Latin equivalents before ASCII cleanup.
_HOMOGLYPH_MAP = str.maketrans(
    {
        "а": "a",
        "е": "e",
        "і": "i",
        "ј": "j",
        "к": "k",
        "м": "m",
        "о": "o",
        "р": "p",
        "с": "c",
        "т": "t",
        "у": "y",
        "х": "x",
        "ѕ": "s",
        "α": "a",
        "β": "b",
        "ε": "e",
        "ι": "i",
        "κ": "k",
        "μ": "m",
        "ν": "n",
        "ο": "o",
        "ρ": "p",
        "τ": "t",
        "υ": "u",
        "χ": "x",
    }
)


@dataclass(frozen=True)
class WatchlistEntry:
    """Single parsed sanctions watchlist record with a pre-normalized name."""

    entry_id: str
    name: str
    normalized_name: str
    entity_type: str
    program: str
    country: str


@dataclass(frozen=True)
class SanctionsMatch:
    """Best fuzzy match result against the sanctions watchlist."""

    query_name: str
    normalized_query: str
    best_score: float
    matched_entry: WatchlistEntry | None


def normalize_name(name: str) -> str:
    """Normalize a name: strip invisible chars, fold homoglyphs/diacritics, drop suffixes, sort."""
    # Strip invisible format characters (zero-width spaces/joiners, BOM, bidi overrides) first
    # so they cannot split words into separate tokens.
    visible_only = "".join(ch for ch in name if unicodedata.category(ch) != "Cf")
    compat = unicodedata.normalize("NFKC", visible_only).casefold().translate(_HOMOGLYPH_MAP)
    decomposed = unicodedata.normalize("NFKD", compat)
    ascii_folded = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_folded).strip()
    if not cleaned:
        return ""

    tokens = cleaned.split()
    filtered = [token for token in tokens if token not in _LEGAL_SUFFIXES]
    kept = filtered if filtered else tokens
    return " ".join(sorted(kept))


def load_watchlist(csv_path: Path | None = None) -> list[WatchlistEntry]:
    """Load watchlist entries from a CSV file and precompute normalized names."""
    resolved_path = csv_path or get_settings().sanctions_list_path
    entries: list[WatchlistEntry] = []
    with resolved_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            raw_name = (row.get("name") or "").strip()
            if not raw_name:
                continue
            entries.append(
                WatchlistEntry(
                    entry_id=(row.get("entry_id") or "").strip(),
                    name=raw_name,
                    normalized_name=normalize_name(raw_name),
                    entity_type=(row.get("entity_type") or "").strip(),
                    program=(row.get("program") or "").strip(),
                    country=(row.get("country") or "").strip().upper(),
                )
            )
    return entries


def _score_normalized_pair(norm_query: str, norm_entry: str) -> float:
    """Score two normalized names while dampening shared-surname false positives."""
    base = float(fuzz.token_sort_ratio(norm_query, norm_entry))
    q_tokens = norm_query.split()
    e_tokens = norm_entry.split()
    shared = set(q_tokens) & set(e_tokens)
    if not shared:
        return base

    q_diff = [t for t in q_tokens if t not in shared]
    e_diff = [t for t in e_tokens if t not in shared]
    if q_diff and e_diff:
        diff_score = float(fuzz.token_sort_ratio(" ".join(q_diff), " ".join(e_diff)))
        if diff_score < 55.0:
            return (0.65 * base) + (0.35 * diff_score)
    return base


def screen_name(query_name: str, watchlist: list[WatchlistEntry]) -> SanctionsMatch:
    """Return the highest RapidFuzz token-sort score for query_name against watchlist."""
    normalized_query = normalize_name(query_name)
    if not normalized_query or not watchlist:
        return SanctionsMatch(
            query_name=query_name,
            normalized_query=normalized_query,
            best_score=0.0,
            matched_entry=None,
        )

    best_score = -1.0
    best_entry: WatchlistEntry | None = None
    for entry in watchlist:
        score = _score_normalized_pair(normalized_query, entry.normalized_name)
        if score > best_score:
            best_score = score
            best_entry = entry

    return SanctionsMatch(
        query_name=query_name,
        normalized_query=normalized_query,
        best_score=round(best_score, 2),
        matched_entry=best_entry,
    )
