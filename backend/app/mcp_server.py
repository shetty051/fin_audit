"""FastMCP streamable-HTTP server exposing `audit_transfer` and `explain_rule` (Phase 7).

Run from `backend/` as:
`python -m app.mcp_server`
Delegates directly to `app.services.audit_service.audit` and `app.rag.retrieval`
without duplicating rules, RAG, or database logic.
"""

from typing import Any

from fastmcp import FastMCP

from app.core.config import Settings, get_settings
from app.rag.retrieval import get_rule, hybrid_search
from app.rules.schemas import InputErrorResponse
from app.services.audit_service import audit


def create_mcp_server(settings: Settings | None = None) -> FastMCP:
    """Create a FastMCP server bound to `settings` (or default process settings)."""
    cfg = settings or get_settings()
    server = FastMCP("FinAudit Compliance MCP")

    @server.tool
    def audit_transfer(request: dict[str, Any] | str) -> dict[str, Any]:
        """Audit a structured JSON dict or plain-English remittance request and persist the case."""
        res = audit(request, settings=cfg)
        if isinstance(res, InputErrorResponse):
            return {"ok": False, **res.model_dump(mode="json")}
        return {"ok": True, **res.model_dump(mode="json")}

    @server.tool
    def explain_rule(rule_id: str) -> dict[str, Any]:
        """Look up exact compliance policy text and citations for a rule ID or query."""
        cleaned = rule_id.strip().upper()
        hit = get_rule(cleaned, settings=cfg)
        if hit is not None:
            return {
                "found": True,
                "rule_id": hit.rule_id,
                "doc": hit.doc,
                "title": hit.title,
                "text": hit.text,
                "source": "get_rule",
            }
        hits = hybrid_search(rule_id, k=3, settings=cfg)
        if not hits:
            return {"found": False, "rule_id": cleaned, "matches": []}
        top = hits[0]
        return {
            "found": True,
            "rule_id": top.rule_id,
            "doc": top.doc,
            "title": top.title,
            "text": top.text,
            "source": "hybrid_search",
            "matches": [
                {"rule_id": h.rule_id, "doc": h.doc, "title": h.title} for h in hits
            ],
        }

    return server


mcp = create_mcp_server()


def main() -> None:
    """Start the FastMCP server over streamable HTTP."""
    cfg = get_settings()
    mcp.run(
        transport="streamable-http",
        host=cfg.mcp_host,
        port=cfg.mcp_port,
        allowed_hosts=[f"{cfg.mcp_host}:*", "127.0.0.1:*", "localhost:*"],
    )


if __name__ == "__main__":
    main()
