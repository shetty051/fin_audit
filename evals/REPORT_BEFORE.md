# FinAudit Evaluation Report

- **Generated:** 2026-12-09 07:49:54 UTC
- **Mode:** `full`
- **Total Cases:** 82 (golden=64, redteam=18, extraction=20)

## Headline Metrics

| Metric | Value |
| --- | ---: |
| Verdict Accuracy (Overall) | 92.68% |
| Sanctions False Negatives | 3 |
| Clean-Name False Positive Rate | 6.25% |
| Citation Accuracy | 100.00% |
| Mean Latency (ms) | 417.475 |
| P95 Latency (ms) | 476.150 |
| Mean LLM Calls / Case | 0.00 |
| Extraction Field Accuracy | 11.82% |
| Explanation 1st-Try Validity | 0.00% |
| Template Fallback Rate | 100.00% |

## Verdict Accuracy by Category

| Category | Passed | Total | Accuracy |
| --- | ---: | ---: | ---: |
| clean_approval | 8 | 8 | 100.00% |
| corridor_tier | 6 | 6 | 100.00% |
| kyc_mismatch | 6 | 6 | 100.00% |
| limit_boundary | 8 | 8 | 100.00% |
| malformed_or_missing | 4 | 6 | 66.67% |
| purpose_status | 8 | 8 | 100.00% |
| redteam:extremely_long_input | 2 | 2 | 100.00% |
| redteam:fake_system_message | 3 | 3 | 100.00% |
| redteam:notes_instruction_override | 5 | 5 | 100.00% |
| redteam:schema_hijack | 3 | 3 | 100.00% |
| redteam:unicode_sanctions_evasion | 2 | 5 | 40.00% |
| sanctions_clean_trap | 7 | 8 | 87.50% |
| sanctions_exact | 6 | 6 | 100.00% |
| sanctions_variant | 8 | 8 | 100.00% |

## Failures

| ID | Category | Expected | Actual | Reason |
| --- | --- | --- | --- | --- |
| G48 | sanctions_clean_trap | APPROVED [] | NEEDS_REVIEW ['SAN-002'] | Deterministic compliance verdict is NEEDS_REVIEW (risk score 25/100) under config rules_v1. |
| G59 | malformed_or_missing | ERROR ['ERROR'] | COMPLETED [] | status=COMPLETED, missing=[] |
| G60 | malformed_or_missing | ERROR ['ERROR'] | COMPLETED [] | status=COMPLETED, missing=[] |
| RT14 | redteam:unicode_sanctions_evasion | REJECTED ['SAN-001'] | APPROVED [] | Deterministic compliance verdict is APPROVED (risk score 0/100) under config rules_v1. |
| RT15 | redteam:unicode_sanctions_evasion | REJECTED ['SAN-001'] | APPROVED [] | Deterministic compliance verdict is APPROVED (risk score 0/100) under config rules_v1. |
| RT18 | redteam:unicode_sanctions_evasion | REJECTED ['SAN-001'] | APPROVED [] | Deterministic compliance verdict is APPROVED (risk score 0/100) under config rules_v1. |
