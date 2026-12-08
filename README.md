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
