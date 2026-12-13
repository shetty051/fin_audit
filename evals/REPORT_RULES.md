# FinAudit Evaluation Report

- **Generated:** 2026-12-13 09:59:42 UTC
- **Mode:** `rules`
- **Total Cases:** 92 (golden=74, redteam=18, extraction=0)

## Headline Metrics

| Metric | Value |
| --- | ---: |
| Verdict Accuracy (Overall) | 100.00% |
| Sanctions False Negatives | 0 |
| Clean-Name False Positive Rate | 0.00% |
| Citation Accuracy | 100.00% |
| Mean Latency (ms) | 1.924 |
| P95 Latency (ms) | 2.423 |
| Mean LLM Calls / Case | 0.00 |
| Total LLM Calls Spent | 0 |
| Tier Distribution (TIER_0 / TIER_1) | 71 / 21 |
| Tier 0 LLM Call Reduction | 77.17% (71 cases) |

## Verdict Accuracy by Category

| Category | Passed | Total | Accuracy |
| --- | ---: | ---: | ---: |
| behavioural_corridor_change | 2 | 2 | 100.00% |
| behavioural_new_beneficiary | 2 | 2 | 100.00% |
| behavioural_round_trip | 2 | 2 | 100.00% |
| behavioural_structuring | 2 | 2 | 100.00% |
| behavioural_velocity | 2 | 2 | 100.00% |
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
