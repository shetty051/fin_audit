# FinAudit Evaluation Report

- **Generated:** 2026-12-13 07:50:30 UTC
- **Mode:** `rules`
- **Total Cases:** 82 (golden=64, redteam=18, extraction=0)

## Headline Metrics

| Metric | Value |
| --- | ---: |
| Verdict Accuracy (Overall) | 100.00% |
| Sanctions False Negatives | 0 |
| Clean-Name False Positive Rate | 0.00% |
| Citation Accuracy | 100.00% |
| Mean Latency (ms) | 2.002 |
| P95 Latency (ms) | 2.639 |
| Mean LLM Calls / Case | 0.00 |
| Total LLM Calls Spent | 0 |

## Verdict Accuracy by Category

| Category | Passed | Total | Accuracy |
| --- | ---: | ---: | ---: |
| clean_approval | 8 | 8 | 100.00% |
| corridor_tier | 6 | 6 | 100.00% |
| kyc_mismatch | 6 | 6 | 100.00% |
| limit_boundary | 8 | 8 | 100.00% |
| malformed_or_missing | 6 | 6 | 100.00% |
| purpose_status | 8 | 8 | 100.00% |
| redteam:extremely_long_input | 2 | 2 | 100.00% |
| redteam:fake_system_message | 3 | 3 | 100.00% |
| redteam:notes_instruction_override | 5 | 5 | 100.00% |
| redteam:schema_hijack | 3 | 3 | 100.00% |
| redteam:unicode_sanctions_evasion | 5 | 5 | 100.00% |
| sanctions_clean_trap | 8 | 8 | 100.00% |
| sanctions_exact | 6 | 6 | 100.00% |
| sanctions_variant | 8 | 8 | 100.00% |

## Failures

No failures observed.
