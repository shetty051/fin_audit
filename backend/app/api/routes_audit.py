"""FastAPI routes for single remittance audit, CSV batch upload, and policy Q&A."""

import json
import tempfile
from pathlib import Path

from fastapi import APIRouter, Request

from app.agent.graph import ask_policy
from app.api.schemas import PolicyAskRequest, PolicyAskResponse
from app.api.security import ApiHttpError, WriteAuth, get_app_settings
from app.core.config import Settings
from app.rules.schemas import InputErrorResponse
from app.services.audit_service import AuditResult, audit
from app.services.batch import BatchSummary, process_batch_csv

router = APIRouter(prefix="/v1", tags=["audit"])


@router.post(
    "/audit",
    response_model=AuditResult,
    dependencies=[WriteAuth],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": {"type": "object"}},
                "text/plain": {"schema": {"type": "string"}},
            },
        }
    },
)
async def post_audit(request: Request) -> AuditResult:
    """Audit a single remittance from structured JSON or plain-English text."""
    settings: Settings = get_app_settings(request)
    raw_bytes = await request.body()
    raw_text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not raw_text:
        raise ApiHttpError(
            status_code=422,
            error_code="EMPTY_REQUEST",
            message="Request body must not be empty.",
        )

    payload: dict | str
    content_type = request.headers.get("content-type", "").lower()
    if "application/json" in content_type or raw_text.startswith("{"):
        try:
            decoded = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ApiHttpError(
                status_code=422,
                error_code="INVALID_JSON",
                message=f"Malformed JSON payload: {exc}",
            ) from exc
        if isinstance(decoded, dict) and "text" in decoded and "amount" not in decoded:
            payload = str(decoded["text"])
        elif isinstance(decoded, (dict, str)):
            payload = decoded
        else:
            raise ApiHttpError(
                status_code=422,
                error_code="INVALID_REQUEST",
                message="JSON body must be an object or plain-English string.",
            )
    else:
        payload = raw_text

    llm_client = getattr(request.app.state, "llm_client", None)
    result = audit(payload, settings=settings, llm_client=llm_client)
    if isinstance(result, InputErrorResponse):
        raise ApiHttpError(
            status_code=422,
            error_code=result.error_code,
            message=result.message,
            details=result.errors,
        )
    return result


@router.post(
    "/audit/batch",
    response_model=BatchSummary,
    dependencies=[WriteAuth],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                },
                "text/csv": {"schema": {"type": "string"}},
            },
        }
    },
)
async def post_audit_batch(request: Request) -> BatchSummary:
    """Process a CSV remittance batch (multipart upload, raw CSV, or JSON `csv_content`)."""
    settings: Settings = get_app_settings(request)
    content_type = request.headers.get("content-type", "").lower()

    csv_text = ""
    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise ApiHttpError(
                status_code=422,
                error_code="MISSING_FILE",
                message="Multipart form must include a 'file' CSV field.",
            )
        csv_text = (await upload.read()).decode("utf-8", errors="replace")
    else:
        raw_text = (await request.body()).decode("utf-8", errors="replace")
        if "application/json" in content_type or raw_text.lstrip().startswith("{"):
            try:
                decoded = json.loads(raw_text)
                csv_text = str(decoded.get("csv_content", "")) if isinstance(decoded, dict) else ""
            except json.JSONDecodeError as exc:
                raise ApiHttpError(
                    status_code=422,
                    error_code="INVALID_JSON",
                    message=f"Malformed JSON batch body: {exc}",
                ) from exc
        else:
            csv_text = raw_text

    if not csv_text.strip():
        raise ApiHttpError(
            status_code=422,
            error_code="EMPTY_CSV",
            message="Batch CSV payload must not be empty.",
        )

    with tempfile.TemporaryDirectory() as tmp_dir:
        csv_path = Path(tmp_dir) / "batch_upload.csv"
        csv_path.write_text(csv_text, encoding="utf-8")
        try:
            llm_client = getattr(request.app.state, "llm_client", None)
            return process_batch_csv(csv_path, settings=settings, llm_client=llm_client)
        except ValueError as exc:
            raise ApiHttpError(
                status_code=422,
                error_code="BATCH_LIMIT_EXCEEDED",
                message=str(exc),
            ) from exc


@router.post("/policy/ask", response_model=PolicyAskResponse, dependencies=[WriteAuth])
def post_policy_ask(request: Request, body: PolicyAskRequest) -> PolicyAskResponse:
    """Answer a compliance policy question with rule-cited RAG context and degradation status."""
    settings: Settings = get_app_settings(request)
    llm_client = getattr(request.app.state, "llm_client", None)
    out = ask_policy(body.question, settings=settings, llm_client=llm_client)
    expl = out.explanation
    return PolicyAskResponse(
        question=body.question,
        summary=expl.summary if expl else "",
        reasons=expl.reasons if expl else [],
        next_steps=expl.next_steps if expl else [],
        citations=out.citations,
        explanation_source=out.explanation_source,
        degraded=out.degraded,
        degraded_reason=out.degraded_reason,
        llm_calls=out.llm_calls,
        latency_ms=out.latency_ms,
    )
