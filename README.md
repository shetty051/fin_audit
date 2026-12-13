# FinAudit

## 2-Minute Explanation

FinAudit is an explainable compliance and audit engine for outward cross-border remittances. Every remittance request passes through a three-stage pipeline before an analyst or automated workflow clears or escalates it:

1. **Hard numbers first, never guessed by an LLM.** Deterministic Python rules verify annual outward limits, KYC tier caps, transaction velocity, structuring patterns, purpose codes, and fuzzy sanctions screening against authoritative threshold and watchlist files.
2. **Policies grounded in real citations.** When a transaction triggers a flag or needs regulatory context, a hybrid RAG engine retrieves exact clauses from policy circulars and regulatory handbooks using keyword + vector search, rank fusion, and reranking.
3. **Explainable synthesis with tamper-evident logs.** A LangGraph investigation agent (backed by MCP tools and Gemini) combines the deterministic rule outcomes and cited policy clauses into a structured audit memo, recording every decision step in a cryptographic hash chain.

## The Three Workers

| Worker | Module | Responsibility | Guarantees |
| --- | --- | --- | --- |
| **Rules Worker** | `backend/app/rules` | Evaluates deterministic compliance checks (annual outward limit, KYC tier, purpose code, velocity, structuring, fuzzy sanctions screening). | 100% reproducible, zero LLM involvement for math or thresholds. |
| **RAG Worker** | `backend/app/rag` | Retrieves relevant regulatory circulars and internal policies via hybrid search (BM25 + vector), rank fusion, and reranking. | Grounded citations pointing to exact policy sections and chunks. |
| **Agent Worker** | `backend/app/agent` | Orchestrates multi-step investigation via LangGraph and MCP tools, synthesizes the compliance rationale, and seals the trail via hash chaining. | Structured audit trail; never overrides hard deterministic rule blocks. |

## Repository Layout

- `backend/` — FastAPI service, core config/logging, rules, RAG, agent, DB, services, policies, and tests.
- `web/` — Frontend workspace (reserved for upcoming UI phase).
- `evals/` — Evaluation datasets and regression harnesses.
- `docs/` — Plain-English concepts glossary and phase-by-phase build notes.
- `deploy/` — Deployment manifests and runtime configurations.

## Evaluation Results (BEFORE vs AFTER Root-Cause Fixes)

Evaluated across `evals/golden.jsonl` (64 cases) and `evals/redteam.jsonl` (18 attack cases) after fixing three root causes: stripping Unicode `Cf` invisible format characters and mapping Cyrillic/Greek homoglyphs in `app/rules/sanctions.py`, dampening shared-surname false positives when non-shared tokens diverge, and routing partial/malformed JSON objects directly to `audit` intake instead of `policy_qa` in `app/agent/intake.py`.

| Metric | BEFORE (`rules`) | AFTER (`rules`) | BEFORE (`full`, offline) | AFTER (`full`, offline) | LIVE Pilot (10 cases, `gemini-4-hydrogen`) | LIVE Full (`gemini-embedding-001` + Free Tier cap) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Verdict Accuracy (Overall) | 95.12% | **100.00%** | 92.68% | **100.00%** | **100.00%** | **100.00%** |
| Sanctions False Negatives | 3 | **0** | 3 | **0** | **0** | **0** |
| Clean-Name False Positive Rate | 6.25% | **0.00%** | 6.25% | **0.00%** | **0.00%** | **0.00%** |
| Malformed / Missing JSON Accuracy | 100.00% | **100.00%** | 66.67% | **100.00%** | — | **100.00%** |
| Citation Accuracy | 100.00% | **100.00%** | 100.00% | **100.00%** | **100.00%** | **100.00%** |
| Explanation 1st-Try Validity | — | — | 0.00% | 0.00% | **100.00%** | 1.32% *(Free Tier 20 RPD hit)* |
| Template Fallback Rate | — | — | 100.00% | 100.00% | **0.00%** | 98.68% *(graceful 429 fallback)* |
| Extraction Field Accuracy | — | — | 11.82% | 11.82% | **88.18%** | 11.82% *(429 daily cap)* |
| Mean LLM Calls / Total Calls | 0.00 / 0 | 0.00 / 0 | 0.00 / 0 | 0.00 / 0 | **1.00 / 20** | 0.93 / 96 *(attempted)* |
| Mean / P95 Latency (ms) | 2.39 / 4.45 | **1.62 / 1.96** | 417.48 / 476.15 | **522.95 / 778.12** | 21,457.76 / 110,052.59 | 6,061.61 / 6,599.37 |

- **Live Retrieval (`evals/retrieval_report.md`, `gemini-embedding-001` at 768 dims, 30 queries):** BM25 `96.7%` hit@1 / `100.0%` hit@3 / `100.0%` hit@5; Dense `90.0%` / `100.0%` / `100.0%`; Hybrid (RRF + FlashRank) **`100.0%` / `100.0%` / `100.0%`**.
- **Offline runs** executed with `EMBEDDING_MODE=offline` and no `GEMINI_API_KEY`. **Live Full** ran after the 10-case pilot consumed the Gemini Free Tier daily quota (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, limit `20` RPD on `gemini-4-hydrogen`), verifying live `gemini-embedding-001` retrieval on all 76 valid cases and graceful template degradation under `429 RESOURCE_EXHAUSTED`.

## Local Setup (Windows PowerShell)

```powershell
cd C:\dev\finAudit\backend
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
uvicorn app.api.main:app --reload --host 127.0.0.1 --port 8000
```

Run checks:

```powershell
cd C:\dev\finAudit\backend
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest
```
