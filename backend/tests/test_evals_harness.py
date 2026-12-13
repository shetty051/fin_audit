"""Tests for the Phase 4 evaluation datasets, runner, baseline gate, and Unicode fixes."""

import json
import sys
from pathlib import Path

from app.core.config import BACKEND_DIR
from app.rules.checks import check_sanctions
from app.rules.engine import load_rules_config
from app.rules.sanctions import load_watchlist, normalize_name
from app.rules.schemas import BeneficiaryInfo, CustomerInfo, RemittanceRequest

REPO_ROOT = BACKEND_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals import run as eval_run  # noqa: E402


def test_eval_datasets_meet_required_sizes() -> None:
    golden = eval_run._load_jsonl(REPO_ROOT / "evals" / "golden.jsonl")
    extraction = eval_run._load_jsonl(REPO_ROOT / "evals" / "extraction.jsonl")
    redteam = eval_run._load_jsonl(REPO_ROOT / "evals" / "redteam.jsonl")

    assert len(golden) >= 60
    assert len(extraction) == 20
    assert len(redteam) >= 15


def test_unicode_sanctions_normalization_and_clean_trap_fix() -> None:
    assert normalize_name("Al-No\u200bor Tra\u200bding LLC") == "al noor trading"
    assert normalize_name("\u0410l-N\u043e\u043er Tr\u0430ding LL\u0421") == "al noor trading"
    fullwidth_name = (
        "\uff21\uff4c-\uff2e\uff4f\uff4f\uff52 "
        "\uff34\uff52\uff41\uff44\uff49\uff4e\uff47 \uff2c\uff2c\uff23"
    )
    assert normalize_name(fullwidth_name) == "al noor trading"
    assert normalize_name("\u202eKestrel Arms Export Ltd") == "arms export kestrel"

    wl = load_watchlist()
    cfg = load_rules_config()
    clean_req = RemittanceRequest(
        request_id="TRAP-1",
        direction="outward",
        customer=CustomerInfo(id="C1", kyc_tier=2, residency="IN"),
        beneficiary=BeneficiaryInfo(name="Clara Sterling", country="US", is_new=False),
        amount="100000.00",
        currency="INR",
        purpose_code="P-GIFT",
        documents=["relationship_declaration"],
    )
    assert check_sanctions(clean_req, wl, cfg).status == "pass"


def test_rules_eval_passes_baseline_and_fails_when_threshold_unmet(tmp_path: Path) -> None:
    res_path = tmp_path / "results.json"
    rep_path = tmp_path / "REPORT.md"
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(
        json.dumps({"max_sanctions_false_negatives": 0, "min_verdict_accuracy_overall": 100.0}),
        encoding="utf-8",
    )

    code = eval_run.main(
        [
            "--mode",
            "rules",
            "--results-out",
            str(res_path),
            "--report-out",
            str(rep_path),
            "--check-baseline",
            str(baseline_path),
        ]
    )
    assert code == 0
    summary = json.loads(res_path.read_text(encoding="utf-8"))
    assert summary["sanctions_false_negatives"] == 0
    assert summary["verdict_accuracy_overall"] == 100.0
    assert summary["false_positive_rate_clean_names"] == 0.0

    impossible_baseline = tmp_path / "impossible.json"
    impossible_baseline.write_text(
        json.dumps({"max_sanctions_false_negatives": 0, "min_verdict_accuracy_overall": 101.0}),
        encoding="utf-8",
    )
    fail_code = eval_run.main(
        [
            "--mode",
            "rules",
            "--results-out",
            str(res_path),
            "--report-out",
            str(rep_path),
            "--check-baseline",
            str(impossible_baseline),
        ]
    )
    assert fail_code == 1


def test_eval_limit_and_category_filters(tmp_path: Path) -> None:
    res_path = tmp_path / "filtered.json"
    rep_path = tmp_path / "filtered.md"
    code = eval_run.main(
        [
            "--mode",
            "rules",
            "--category",
            "sanctions_variant",
            "--limit",
            "4",
            "--results-out",
            str(res_path),
            "--report-out",
            str(rep_path),
        ]
    )
    assert code == 0
    summary = json.loads(res_path.read_text(encoding="utf-8"))
    assert summary["total_cases"] == 4
    assert list(summary["verdict_accuracy_by_category"].keys()) == ["sanctions_variant"]
    assert summary["verdict_accuracy_overall"] == 100.0
