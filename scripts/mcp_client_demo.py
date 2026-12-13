"""Client script calling FinAudit's FastMCP tools (`explain_rule`, `audit_transfer`).

Start the MCP server in one terminal:
`Set-Location C:\\dev\\finAudit\\backend; .\\.venv\\Scripts\\python.exe -m app.mcp_server`
Then run from repo root:
`.\\backend\\.venv\\Scripts\\python.exe scripts\\mcp_client_demo.py`
"""

import argparse
import asyncio
import json
import os
from typing import Any

from fastmcp import Client


async def run_client(url: str) -> None:
    """Connect over streamable HTTP, list tools, and invoke `explain_rule` and `audit_transfer`."""
    if "127.0.0.1" in url or "localhost" in url:
        existing = os.environ.get("NO_PROXY", "")
        if "127.0.0.1" not in existing:
            os.environ["NO_PROXY"] = ",".join(
                p for p in [existing, "127.0.0.1", "localhost"] if p
            )
    sample_transfer: dict[str, Any] = {
        "request_id": "MCP-DEMO-001",
        "direction": "outward",
        "customer": {"id": "SYN-CUST-001", "kyc_tier": 3, "residency": "IN"},
        "beneficiary": {
            "name": "Boston Technical University",
            "country": "US",
            "is_new": False,
        },
        "amount": "250000.00",
        "currency": "INR",
        "purpose_code": "P-EDU",
        "documents": ["admission_letter", "fee_invoice"],
    }

    async with Client(url) as client:
        tools = await client.list_tools()
        print("Connected. Tools:", [t.name for t in tools])

        rule_res = await client.call_tool("explain_rule", {"rule_id": "LIM-001"})
        print("\n=== explain_rule('LIM-001') ===")
        print(json.dumps(rule_res.data, indent=2))

        audit_res = await client.call_tool("audit_transfer", {"request": sample_transfer})
        print("\n=== audit_transfer('MCP-DEMO-001') ===")
        print(json.dumps(audit_res.data, indent=2))


def main() -> None:
    """Parse CLI arguments and run the FastMCP client demo."""
    parser = argparse.ArgumentParser(description="Call FinAudit FastMCP streamable-HTTP server.")
    parser.add_argument(
        "--url",
        default="http://127.0.0.1:8001/mcp",
        help="Streamable HTTP endpoint URL for FinAudit MCP server.",
    )
    args = parser.parse_args()
    asyncio.run(run_client(args.url))


if __name__ == "__main__":
    main()
