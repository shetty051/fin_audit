"""Policy template rendering and rule-section chunking for FinAudit RAG.

This module loads `data/config/rules_v1.json`, resolves all `{{placeholder}}`
tokens inside the Markdown policy templates so prose and engine math never
diverge, and splits each document into `PolicyChunk` objects keyed by rule ID.
"""

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.rules.money import format_inr, format_money, round_money, to_decimal

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")
_SECTION_HEADER_RE = re.compile(r"^##\s+([A-Z]{2,5}-\d{3})\s+(.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class PolicyChunk:
    """Single rendered policy rule section with provenance metadata."""

    rule_id: str
    doc_name: str
    title: str
    text: str
    config_version: str

    @property
    def searchable_text(self) -> str:
        """Combined heading and body text indexed by BM25, Chroma, and FlashRank."""
        return f"{self.rule_id} {self.title}\n\n{self.text}"


def build_template_context(rules_config: dict[str, Any]) -> dict[str, str]:
    """Flatten rules_v1.json values into string placeholders for policy templates."""
    fx_table = rules_config["fx_table"]
    rates = fx_table["rates_to_inr"]
    usd_rate = to_decimal(rates["USD"]["rate"])
    annual_usd = round_money(to_decimal(rules_config["annual_limit_usd"]["value"]))
    annual_inr_equiv = round_money(annual_usd * usd_rate)

    purposes = rules_config["purpose_catalogue"]
    permitted = sorted(k for k, v in purposes.items() if v["status"] == "permitted")
    restricted = sorted(k for k, v in purposes.items() if v["status"] == "restricted")
    prohibited = sorted(k for k, v in purposes.items() if v["status"] == "prohibited")

    corridor = rules_config["corridor_risk"]
    countries = corridor["countries"]
    low_c = sorted(k for k, v in countries.items() if v == "low")
    med_c = sorted(k for k, v in countries.items() if v == "medium")
    high_c = sorted(k for k, v in countries.items() if v == "high")

    kyc = rules_config["kyc_tier_limits_inr"]
    sanctions = rules_config["sanctions_thresholds"]
    review_thr = rules_config["review_thresholds_inr"]

    ctx: dict[str, str] = {
        "base_currency": str(rules_config["base_currency"]),
        "config_version": str(rules_config["config_version"]),
        "fx.table_date": str(fx_table["fx_table_date"]),
        "fx.usd_to_inr": format_inr(usd_rate),
        "fx.supported_currencies": ", ".join(sorted(rates.keys())),
        "limit.annual_usd": format_money(annual_usd, "USD"),
        "limit.annual_inr_equiv": format_inr(annual_inr_equiv),
        "kyc.tier_1_max_inr": format_inr(kyc["1"]["max_tx_inr"]),
        "kyc.tier_2_max_inr": format_inr(kyc["2"]["max_tx_inr"]),
        "kyc.tier_3_max_inr": format_inr(kyc["3"]["max_tx_inr"]),
        "purpose.permitted_codes": ", ".join(permitted),
        "purpose.restricted_codes": ", ".join(restricted),
        "purpose.prohibited_codes": ", ".join(prohibited),
        "purpose.edu_docs": ", ".join(purposes["P-EDU"]["required_documents"]),
        "purpose.invest_docs": ", ".join(purposes["P-INVEST"]["required_documents"]),
        "corridor.low_countries": ", ".join(low_c),
        "corridor.medium_countries": ", ".join(med_c),
        "corridor.high_countries": ", ".join(high_c),
        "corridor.default_risk": str(corridor["default_risk"]),
        "corridor.medium_checks": ", ".join(corridor["tiers"]["medium"]["enhanced_checks"]),
        "corridor.high_checks": ", ".join(corridor["tiers"]["high"]["enhanced_checks"]),
        "sanctions.reject_threshold": str(sanctions["reject_at_or_above"]["value"]),
        "sanctions.review_threshold": str(sanctions["review_at_or_above"]["value"]),
        "velocity.window_hours": str(review_thr["velocity_window_hours"]["value"]),
        "velocity.max_tx_count": str(review_thr["velocity_max_tx_count"]["value"]),
        "structuring.lookback_days": str(review_thr["structuring_lookback_days"]["value"]),
        "structuring.window_threshold_inr": format_inr(
            review_thr["structuring_window_threshold_inr"]["value"]
        ),
        "behavioural.new_beneficiary_high_value_inr": format_inr(
            review_thr["new_beneficiary_high_value_inr"]["value"]
        ),
        "behavioural.round_trip_window_days": str(review_thr["round_trip_window_days"]["value"]),
        "behavioural.round_trip_tolerance_pct": str(
            review_thr["round_trip_tolerance_pct"]["value"]
        ),
        "behavioural.round_trip_min_inr": format_inr(review_thr["round_trip_min_inr"]["value"]),
        "behavioural.corridor_change_min_history": str(
            review_thr["corridor_change_min_history"]["value"]
        ),
    }

    for rule_id, weights in rules_config.get("risk_weights", {}).items():
        for status_key, weight_val in weights.items():
            if status_key != "needs_verification":
                ctx[f"risk_weights.{rule_id}.{status_key}"] = str(weight_val)

    return ctx


def render_policy_template(template_text: str, context: dict[str, str]) -> str:
    """Replace all {{key}} placeholders using context, raising on any unresolved key."""
    missing: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in context:
            missing.append(key)
            return match.group(0)
        return context[key]

    rendered = _PLACEHOLDER_RE.sub(_replace, template_text)
    if missing:
        raise ValueError(f"Unresolved policy template placeholders: {sorted(set(missing))}")
    return rendered


def split_policy_sections(
    rendered_markdown: str,
    doc_name: str,
    config_version: str,
) -> list[PolicyChunk]:
    """Split a rendered Markdown policy document into per-rule PolicyChunk objects."""
    matches = list(_SECTION_HEADER_RE.finditer(rendered_markdown))
    if not matches:
        raise ValueError(f"No '## RULE-ID Title' sections found in policy document {doc_name}.")

    chunks: list[PolicyChunk] = []
    for idx, match in enumerate(matches):
        rule_id = match.group(1).strip()
        title = match.group(2).strip()
        body_start = match.end()
        body_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(rendered_markdown)
        body = rendered_markdown[body_start:body_end].strip()
        chunks.append(
            PolicyChunk(
                rule_id=rule_id,
                doc_name=doc_name,
                title=title,
                text=body,
                config_version=config_version,
            )
        )
    return chunks


def load_and_chunk_policies(
    policies_dir: Path | None = None,
    rules_config_path: Path | None = None,
) -> list[PolicyChunk]:
    """Load rules_v1.json, render every policy template, and return all PolicyChunks."""
    settings = get_settings()
    resolved_policies = policies_dir or settings.policies_dir
    resolved_rules = rules_config_path or settings.thresholds_file_path

    rules_config = json.loads(resolved_rules.read_text(encoding="utf-8"), parse_float=Decimal)
    context = build_template_context(rules_config)
    config_version = str(rules_config["config_version"])

    chunks: list[PolicyChunk] = []
    for md_path in sorted(resolved_policies.glob("*.md")):
        raw_text = md_path.read_text(encoding="utf-8")
        rendered = render_policy_template(raw_text, context)
        chunks.extend(split_policy_sections(rendered, md_path.name, config_version))
    return chunks


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenize text for BM25 while preserving both hyphenated codes and sub-tokens."""
    tokens: list[str] = []
    for raw_tok in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower()):
        tokens.append(raw_tok)
        if "-" in raw_tok:
            tokens.extend(part for part in raw_tok.split("-") if part)
    return tokens
