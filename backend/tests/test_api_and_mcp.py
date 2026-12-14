"""FastAPI and FastMCP integration tests covering auth, rate limits, routes, caps, and logging."""

import asyncio
import json
import re
from pathlib import Path

from alembic.config import Config
from fastapi.testclient import TestClient
from fastmcp import Client

from alembic import command
from app.api.main import create_app
from app.api.security import reset_rate_limiter
from app.core.config import Settings
from app.core.llm import GeminiLLMClient, reset_daily_llm_calls
from app.mcp_server import create_mcp_server

WRITE_HEADERS = {"X-API-Key": "test-write-secret"}
READ_HEADERS = {"X-API-Key": "test-read-secret"}


class _FakeGeminiPart:
    def __init__(self, text: str) -> None:
        self.text = text


class _FakeModels:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)

    def generate_content(self, **_kwargs):
        text = self._responses.pop(0) if self._responses else "{}"
        return type("Resp", (), {"text": text, "usage_metadata": None})()


class _FakeGenAIClient:
    def __init__(self, responses: list[str]) -> None:
        self.models = _FakeModels(responses)


def _setup_app(
    tmp_path: Path,
    *,
    rate_limit: int = 100,
    max_bytes: int = 1_048_576,
    daily_cap: int = 50,
    fake_responses: list[str] | None = None,
) -> tuple[TestClient, Settings]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "api_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    reset_rate_limiter()
    reset_daily_llm_calls()
    settings = Settings(
        database_url=db_url,
        api_write_keys="test-write-secret",
        api_read_keys="test-read-secret",
        cors_origins="http://localhost:3000",
        rate_limit_per_minute=rate_limit,
        rate_limit_window_seconds=60,
        max_request_bytes=max_bytes,
        llm_daily_call_cap=daily_cap,
        gemini_api_key="test-key" if fake_responses else "",
        embedding_mode="offline",
    )
    app = create_app(settings)
    if fake_responses is not None:
        app.state.llm_client = GeminiLLMClient(
            settings=settings, client=_FakeGenAIClient(fake_responses)
        )
    return TestClient(app), settings


def _clean_payload(req_id: str = "API-CLEAN-1") -> dict:
    return {
        "request_id": req_id,
        "direction": "outward",
        "customer": {"id": "API-CUST-1", "kyc_tier": 3, "residency": "IN"},
        "beneficiary": {"name": "Boston Technical University", "country": "US", "is_new": False},
        "amount": "250000.00",
        "currency": "INR",
        "purpose_code": "P-EDU",
        "documents": ["admission_letter", "fee_invoice"],
    }


def _review_payload(req_id: str = "API-REV-1") -> dict:
    return {
        "request_id": req_id,
        "direction": "outward",
        "customer": {"id": "API-CUST-2", "kyc_tier": 3, "residency": "IN"},
        "beneficiary": {"name": "Desert Pearl Trading", "country": "AE", "is_new": False},
        "amount": "250000.00",
        "currency": "INR",
        "purpose_code": "P-GIFT",
        "documents": ["relationship_declaration"],
    }


def test_auth_rate_limit_size_limit_cors_and_request_id(tmp_path: Path, capsys) -> None:
    client, _ = _setup_app(tmp_path, rate_limit=3, max_bytes=1200)
    with client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/docs").status_code == 200

        r_no_auth = client.get("/v1/cases", headers={"X-Request-ID": "req-auth-fail"})
        assert r_no_auth.status_code == 401
        assert r_no_auth.headers["X-Request-ID"] == "req-auth-fail"
        assert r_no_auth.json()["error_code"] == "UNAUTHORIZED"

        r_read_write = client.post("/v1/audit", headers=READ_HEADERS, json=_clean_payload())
        assert r_read_write.status_code == 403
        assert r_read_write.json()["error_code"] == "FORBIDDEN"

        r_cors = client.get(
            "/v1/cases",
            headers={**READ_HEADERS, "Origin": "http://localhost:3000"},
        )
        assert r_cors.status_code == 200
        assert r_cors.headers.get("access-control-allow-origin") == "http://localhost:3000"

        # Exceed rate_limit=3 on READ_HEADERS (3 allowed reads, 4th triggers 429)
        assert client.get("/v1/cases", headers=READ_HEADERS).status_code == 200
        assert client.get("/v1/cases", headers=READ_HEADERS).status_code == 200
        r_429 = client.get("/v1/cases", headers=READ_HEADERS)
        assert r_429.status_code == 429 and r_429.json()["error_code"] == "RATE_LIMITED"

        # Request body size limit (>1200 bytes -> 413)
        r_big = client.post(
            "/v1/audit",
            headers={**WRITE_HEADERS, "X-Request-ID": "req-too-big"},
            json={**_clean_payload("API-BIG"), "notes": "x" * 1500},
        )
        assert r_big.status_code == 413
        assert r_big.json()["error_code"] == "PAYLOAD_TOO_LARGE"
        assert r_big.json()["request_id"] == "req-too-big"

    out = capsys.readouterr().out
    log_lines = [json.loads(line) for line in out.splitlines() if line.strip().startswith("{")]
    assert any(line.get("request_id") == "req-auth-fail" for line in log_lines)


def test_all_api_endpoints_and_validation_errors(tmp_path: Path) -> None:
    extraction_json = json.dumps(
        {
            "request_id": "API-NL-1",
            "direction": "outward",
            "customer_id": "API-CUST-NL",
            "kyc_tier": 3,
            "residency": "IN",
            "beneficiary_name": "Boston Technical University",
            "beneficiary_country": "US",
            "beneficiary_is_new": False,
            "amount": "10000.00",
            "currency": "USD",
            "purpose_code": "P-EDU",
            "documents": ["admission_letter", "fee_invoice"],
            "missing_fields": [],
        }
    )
    policy_json = json.dumps(
        {
            "summary": "Rule LIM-001 sets the annual outward limit.",
            "reasons": [{"rule_id": "LIM-001", "text": "Annual cap is defined in USD."}],
            "next_steps": ["Check FY utilization before remitting."],
        }
    )
    client, _ = _setup_app(tmp_path, fake_responses=[extraction_json, policy_json])

    with client:
        # 1. JSON audit (Tier 0 APPROVED) & plain-English audit
        r1 = client.post("/v1/audit", headers=WRITE_HEADERS, json=_clean_payload("API-A1"))
        assert r1.status_code == 200 and r1.json()["verdict"] == "APPROVED"

        r_nl = client.post(
            "/v1/audit",
            headers={**WRITE_HEADERS, "Content-Type": "text/plain"},
            content="Send 10,000 USD to Boston Technical University for tuition.",
        )
        assert r_nl.status_code == 200 and r_nl.json()["request_id"] == "API-NL-1"

        # 2. Validation error on incomplete JSON / bad currency
        r_bad = client.post(
            "/v1/audit", headers=WRITE_HEADERS, json={**_clean_payload("BAD"), "currency": "XYZ"}
        )
        assert r_bad.status_code == 422 and r_bad.json()["error_code"] == "UNSUPPORTED_CURRENCY"

        # 3. NEEDS_REVIEW case -> GET /v1/cases filter -> GET detail -> review -> PDF
        r_rev = client.post("/v1/audit", headers=WRITE_HEADERS, json=_review_payload("API-REV-1"))
        assert r_rev.status_code == 200 and r_rev.json()["status"] == "pending_review"

        r_list = client.get(
            "/v1/cases?verdict=NEEDS_REVIEW&tier=TIER_1&status=pending_review", headers=READ_HEADERS
        )
        assert r_list.status_code == 200 and r_list.json()["total"] == 1

        r_det = client.get("/v1/cases/API-REV-1", headers=READ_HEADERS)
        assert r_det.status_code == 200 and r_det.json()["request_id"] == "API-REV-1"
        assert len(r_det.json()["decision"]["results"]) >= 5
        assert r_det.json()["citations"][0]["text"]
        assert client.get("/v1/cases/DOES-NOT-EXIST", headers=READ_HEADERS).status_code == 404

        r_bad_rev = client.post(
            "/v1/cases/API-REV-1/review",
            headers=WRITE_HEADERS,
            json={"action": "approve", "reviewer": "alice", "reason": ""},
        )
        assert r_bad_rev.status_code == 422

        r_ok_rev = client.post(
            "/v1/cases/API-REV-1/review",
            headers=WRITE_HEADERS,
            json={"action": "approve", "reviewer": "alice", "reason": "Verified docs"},
        )
        assert r_ok_rev.status_code == 200 and r_ok_rev.json()["status"] == "approved"

        r_pdf = client.get("/v1/cases/API-REV-1/pdf", headers=READ_HEADERS)
        assert r_pdf.status_code == 200 and r_pdf.headers["content-type"] == "application/pdf"
        assert len(re.findall(rb"/Type\s*/Page\b", r_pdf.content)) == 1

        # 4. Batch CSV upload
        sample_csv = (
            Path(__file__).resolve().parents[1] / "data" / "samples" / "batch_sample.csv"
        ).read_bytes()
        r_batch = client.post(
            "/v1/audit/batch",
            headers=WRITE_HEADERS,
            files={"file": ("batch_sample.csv", sample_csv, "text/csv")},
        )
        assert r_batch.status_code == 200 and r_batch.json()["processed"] == 15

        # 5. Policy Q&A, Audit-log verify, Metrics, Evals
        r_pol = client.post(
            "/v1/policy/ask",
            headers=WRITE_HEADERS,
            json={"question": "What is the annual outward limit?"},
        )
        assert r_pol.status_code == 200 and "LIM-001" in json.dumps(r_pol.json()["citations"])

        r_ver = client.get("/v1/audit-log/verify", headers=READ_HEADERS)
        assert r_ver.status_code == 200 and r_ver.json()["valid"] is True

        r_met = client.get("/v1/metrics", headers=READ_HEADERS)
        assert r_met.status_code == 200 and r_met.json()["total_cases"] >= 18

        r_eval = client.get("/v1/evals/latest", headers=READ_HEADERS)
        assert r_eval.status_code == 200


def test_daily_cap_exhaustion_degrades_gracefully_and_mcp_tools(tmp_path: Path) -> None:
    # Exhausted daily cap (cap=0): service still returns Tier 0 & degraded Tier 1 + policy QA
    client, settings = _setup_app(tmp_path, daily_cap=0, fake_responses=["{}"])
    with client:
        r_rev = client.post("/v1/audit", headers=WRITE_HEADERS, json=_review_payload("API-CAP-1"))
        assert r_rev.status_code == 200
        body = r_rev.json()
        assert body["verdict"] == "NEEDS_REVIEW"
        assert body["explanation_source"] == "template"
        assert body["degraded"] is True
        assert body["degraded_reason"] == "DAILY_CAP_EXHAUSTED"

        r_pol = client.post(
            "/v1/policy/ask",
            headers=WRITE_HEADERS,
            json={"question": "What is structuring STR-001?"},
        )
        assert r_pol.status_code == 200 and r_pol.json()["degraded"] is True

        r_met = client.get("/v1/metrics", headers=READ_HEADERS)
        assert r_met.status_code == 200 and r_met.json()["degraded"] is True

    # FastMCP server + Client verification against same service layer
    mcp = create_mcp_server(settings)
    assert mcp.http_app(transport="streamable-http") is not None

    async def _call_mcp() -> None:
        async with Client(mcp) as mcp_client:
            tools = {t.name for t in await mcp_client.list_tools()}
            assert {"audit_transfer", "explain_rule"} <= tools
            rule_res = await mcp_client.call_tool("explain_rule", {"rule_id": "LIM-001"})
            assert rule_res.data["found"] is True and rule_res.data["rule_id"] == "LIM-001"
            audit_res = await mcp_client.call_tool(
                "audit_transfer", {"request": _clean_payload("MCP-TEST-1")}
            )
            assert audit_res.data["ok"] is True and audit_res.data["verdict"] == "APPROVED"

    asyncio.run(_call_mcp())
