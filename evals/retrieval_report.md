# FinAudit Retrieval Evaluation Report

- **Generated:** 2026-12-09 07:29:46 UTC
- **Queries:** 30 (`evals/retrieval_queries.jsonl`)
- **Embedding Mode:** OFFLINE DEGRADED (`EMBEDDING_MODE=offline`, hash dim=768)
- **Reranker:** FlashRank (`ms-marco-MiniLM-L-12-v2`, RRF `k=60`)

## Overall Metrics

| Method | hit@1 | hit@3 | hit@5 |
| --- | ---: | ---: | ---: |
| BM25-only | 96.7% | 100.0% | 100.0% |
| Dense-only | 86.7% | 96.7% | 96.7% |
| Hybrid (RRF + FlashRank) | 100.0% | 100.0% | 100.0% |

## Category Breakdown (hit@1 / hit@3 / hit@5)

| Category | Count | BM25-only | Dense-only | Hybrid (RRF + FlashRank) |
| --- | ---: | --- | --- | --- |
| exact | 10 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| paraphrased | 12 | 91.7% / 100.0% / 100.0% | 83.3% / 91.7% / 91.7% | 100.0% / 100.0% / 100.0% |
| tricky | 8 | 100.0% / 100.0% / 100.0% | 75.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |

## Honest Observations & Per-Query Disagreements (Top-1)

| ID | Category | Expected | BM25 #1 | Dense #1 | Hybrid #1 | Query |
| --- | --- | --- | --- | --- | --- | --- |
| Q18 | paraphrased | KYC-001 | KYC-001 | STR-001 | KYC-001 | What is the single-transaction rupee ceiling for a basic onboarding customer? |
| Q21 | paraphrased | LIM-001 | LIM-001 | KYC-001 | LIM-001 | How do you convert incoming currency amounts to rupees and dollars for utilization checks? |
| Q22 | paraphrased | KYC-001 | COR-001 | KYC-001 | KYC-001 | What checks apply when a customer upgrades identity verification to send two crore rupees? |
| Q23 | tricky | COR-001 | COR-001 | SAN-002 | COR-001 | What happens if the destination country code is missing from the corridor table? |
| Q26 | tricky | STR-001 | STR-001 | KYC-001 | STR-001 | Customer sends multiple small wires over several days to stay under the review cap |
