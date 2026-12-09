"""Tests verifying policy template placeholders, rule coverage, word counts, and chunking."""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import BACKEND_DIR, get_settings
from app.rag.chunking import (
    PolicyChunk,
    load_and_chunk_policies,
    render_policy_template,
)

EXPECTED_POLICY_FILES = {
    "Outward_Remittance_Limits.md",
    "Purpose_Codes.md",
    "Corridor_Risk.md",
    "Sanctions_Screening.md",
    "KYC_Tiers.md",
    "Structuring_and_Velocity.md",
}

_PLACEHOLDER_STRIP_RE = re.compile(r"\{\{[^}]+\}\}")
_HEADING_RE = re.compile(r"^##\s+.*$", re.MULTILINE)


def test_all_six_synthetic_policy_files_exist() -> None:
    policies_dir = get_settings().policies_dir
    actual = {path.name for path in policies_dir.glob("*.md")}
    assert actual == EXPECTED_POLICY_FILES
    for path in policies_dir.glob("*.md"):
        assert "SYNTHETIC" in path.read_text(encoding="utf-8")


def test_every_placeholder_resolves_and_every_config_rule_has_section() -> None:
    settings = get_settings()
    rules_cfg = json.loads(
        settings.thresholds_file_path.read_text(encoding="utf-8"),
        parse_float=Decimal,
    )
    chunks = load_and_chunk_policies(settings.policies_dir, settings.thresholds_file_path)

    chunk_ids = {chunk.rule_id for chunk in chunks}
    config_rule_ids = set(rules_cfg["risk_weights"].keys()) | {"VEL-001", "STR-001"}
    missing_sections = config_rule_ids - chunk_ids
    assert not missing_sections, f"Rules missing policy sections: {sorted(missing_sections)}"

    for chunk in chunks:
        assert isinstance(chunk, PolicyChunk)
        assert "{{" not in chunk.text and "}}" not in chunk.text
        assert chunk.doc_name in EXPECTED_POLICY_FILES
        assert chunk.title
        assert chunk.config_version == rules_cfg["config_version"]


def test_every_policy_section_is_80_to_200_words() -> None:
    chunks = load_and_chunk_policies()
    for chunk in chunks:
        word_count = len(chunk.text.split())
        assert 80 <= word_count <= 200, (
            f"{chunk.rule_id} in {chunk.doc_name} has {word_count} words (expected 80-200)"
        )


def test_raw_policy_templates_contain_no_hardcoded_numbers() -> None:
    policies_dir = Path(BACKEND_DIR / "data" / "policies")
    for md_path in sorted(policies_dir.glob("*.md")):
        raw = md_path.read_text(encoding="utf-8")
        without_headings = _HEADING_RE.sub("", raw)
        without_placeholders = _PLACEHOLDER_STRIP_RE.sub("", without_headings)
        without_rule_refs = re.sub(r"\b[A-Z]{2,5}-\d{3}\b", "", without_placeholders)
        stray_digits = re.findall(r"\d+", without_rule_refs)
        assert not stray_digits, f"Hardcoded digits {stray_digits} found in {md_path.name}"


def test_render_policy_template_rejects_unknown_placeholder() -> None:
    with pytest.raises(ValueError, match="Unresolved policy template placeholders"):
        render_policy_template("Limit is {{limit.does_not_exist}}.", {"base_currency": "INR"})
