# FinAudit Retrieval Evaluation Report

- **Generated:** 2026-12-13 07:08:06 UTC
- **Queries:** 30 (`evals/retrieval_queries.jsonl`)
- **Embedding Mode:** GEMINI (`gemini-embedding-001`, dim=768)
- **Reranker:** FlashRank (`ms-marco-MiniLM-L-12-v2`, RRF `k=60`)

## Overall Metrics

| Method | hit@1 | hit@3 | hit@5 |
| --- | ---: | ---: | ---: |
| BM25-only | 96.7% | 100.0% | 100.0% |
| Dense-only | 90.0% | 100.0% | 100.0% |
| Hybrid (RRF + FlashRank) | 100.0% | 100.0% | 100.0% |

## Category Breakdown (hit@1 / hit@3 / hit@5)

| Category | Count | BM25-only | Dense-only | Hybrid (RRF + FlashRank) |
| --- | ---: | --- | --- | --- |
| exact | 10 | 100.0% / 100.0% / 100.0% | 90.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| paraphrased | 12 | 91.7% / 100.0% / 100.0% | 91.7% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| tricky | 8 | 100.0% / 100.0% / 100.0% | 87.5% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |

## Honest Observations & Per-Query Disagreements (Top-1)

| ID | Category | Expected | BM25 #1 | Dense #1 | Hybrid #1 | Query |
| --- | --- | --- | --- | --- | --- | --- |
| Q04 | exact | SAN-001 | SAN-001 | SAN-002 | SAN-001 | SAN-001 RapidFuzz token-sort rejection threshold |
| Q16 | paraphrased | SAN-001 | SAN-001 | SAN-002 | SAN-001 | How are diacritics and corporate suffixes like Pvt Ltd handled before watchlist scoring? |
| Q22 | paraphrased | KYC-001 | COR-001 | KYC-001 | KYC-001 | What checks apply when a customer upgrades identity verification to send two crore rupees? |
| Q25 | tricky | SAN-001 | SAN-001 | SAN-002 | SAN-001 | Can an analyst override a watchlist rejection without sanctions officer signoff? |
