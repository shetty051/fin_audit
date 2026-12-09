# FinAudit Concepts Glossary

A plain-English reference for the compliance, retrieval, and agentic auditing terms used across FinAudit.

## 1. Remittance
A remittance is a transfer of money sent by a person or business to a recipient, usually across international borders. Regulated institutions must verify the sender, the recipient, the amount, and the stated reason before releasing the funds.
- **Example:** A parent in Mumbai wires ₹10,08,000.00 (about USD 12,000.00) to a university in Boston to pay semester tuition.

## 2. Annual Outward Limit
The annual outward limit is the maximum total amount of money an individual or entity is legally allowed to send abroad within a single financial year. Because this regulatory rule is denominated in USD, transfers in INR or other currencies are converted to USD at the dated FX rate to check remaining quota.
- **Example:** Under a USD 250,000.00 annual limit, a customer who has already remitted USD 240,000.00 can send at most USD 10,000.00 (about ₹8,40,000.00) more this year.

## 3. Purpose Code
A purpose code is a standardized regulatory label attached to an international transfer to classify why the money is moving. Different purpose codes carry different documentation rules, tax treatments, and maximum limits.
- **Example:** Transferring funds for overseas university fees uses an education purpose code (`S0305`), while sending money to buy foreign stocks uses a capital-investment code.

## 4. Sanctions Screening
Sanctions screening checks the sender, recipient, and intermediary banks against government watchlists of restricted individuals, organizations, and countries. If a transfer matches a sanctioned party, it must be blocked or escalated for manual compliance review before settlement.
- **Example:** An outward wire to "Al-Noor Trading Co." is halted automatically because that entity appears on an OFAC sanctions list.

## 5. Fuzzy Matching
Fuzzy matching compares names and addresses by similarity rather than requiring an exact character-for-character match. It catches spelling variations, typos, transliterations, or reordered words that bad actors or messy data might introduce.
- **Example:** A fuzzy matcher flags `"Jonathon Smyth"` as a 92% match against watchlisted `"Jonathan Smith"`.

## 6. KYC Tier
Know Your Customer (KYC) tiering groups users by how thoroughly their identity and source of funds have been verified. Higher verification tiers unlock larger INR transaction caps and higher limits, while basic tiers stay tightly capped.
- **Example:** A Tier 1 customer with only basic ID verification is capped at ₹2,00,000.00 per transfer, whereas a fully verified Tier 3 customer can remit up to ₹2,00,00,000.00.

## 7. Structuring
Structuring (also called "smurfing") is the practice of splitting one large transaction into multiple smaller transfers to stay below reporting or approval thresholds. Compliance engines look across recent history to catch patterns of intentionally fragmented payments.
- **Example:** A user sends four separate ₹8,00,000.00 transfers over two days instead of a single ₹32,00,000.00 transfer that would trigger an ₹8,50,000.00 review threshold.

## 8. Velocity
Velocity measures how frequently or rapidly money moves through an account over a rolling time window. Sudden spikes in transaction count or cumulative volume signal potential account takeover, money laundering, or automated abuse.
- **Example:** An account that normally sends one transfer a month suddenly initiates seven outward wires in two hours, triggering a velocity alert.

## 9. RAG
Retrieval-Augmented Generation (RAG) is a technique where an AI system searches an external library of trusted documents before writing an answer. Grounding the model in retrieved passages keeps explanations tied to actual policy text rather than model memory.
- **Example:** Before explaining why an education transfer needs a university invoice, the system retrieves Clause 4.2 from the internal Remittance Policy PDF.

## 10. Hybrid Search
Hybrid search runs two complementary searches at the same time: exact keyword matching (such as BM25) and semantic vector search. Combining them ensures the system finds both exact regulatory codes and conceptually similar wording.
- **Example:** Searching `"S0305 tuition cap"` matches exact `"S0305"` code tables via keywords and `"overseas university fee limits"` via vector embeddings.

## 11. Rank Fusion
Rank fusion merges the separate ordered result lists from keyword search and vector search into a single unified ranking. Methods like Reciprocal Rank Fusion (RRF) reward documents that rank consistently well across both search strategies.
- **Example:** A policy chunk ranked #2 by keyword search and #1 by vector search rises above a chunk that only appeared at #1 in one list.

## 12. Reranking
Reranking takes the top candidate passages from rank fusion and scores each query-document pair together using a deeper cross-encoder or relevance model. This second pass filters out false positives and puts the most directly relevant policy clauses at the very top.
- **Example:** Out of 20 candidate chunks mentioning `"tuition"`, a reranker promotes the single paragraph defining the annual exemption threshold to position #1.

## 13. LangGraph
LangGraph is a Python framework for building stateful, multi-step AI workflows as an explicit graph of nodes and edges. Each step reads and updates a shared state object, making branching, tool retries, and human-in-the-loop approvals predictable and inspectable.
- **Example:** A FinAudit graph routes a clean transfer straight to `approve`, while a flagged transfer branches to `retrieve_policy` -> `draft_memo` -> `analyst_review`.

## 14. MCP
Model Context Protocol (MCP) is an open standard that lets AI agents discover and call external tools, databases, and resources through a uniform client-server interface. Separating tools behind MCP keeps agent logic decoupled from how watchlists, ledgers, or policy stores are implemented.
- **Example:** The investigation agent calls an MCP `get_customer_ytd_total` tool over a standard schema instead of hardcoding SQL queries inside the prompt.

## 15. Hash Chain
A hash chain is a tamper-evident sequence of records where each entry includes a cryptographic hash (such as SHA-256) of its own contents combined with the previous entry's hash. Modifying or deleting any past audit record breaks every subsequent hash in the chain, making tampering immediately detectable.
- **Example:** Audit entry #42 stores `SHA256(entry_42_data + entry_41_hash)`, so altering entry #41 invalidates entry #42's signature.
