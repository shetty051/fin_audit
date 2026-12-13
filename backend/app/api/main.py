"""FastAPI application entrypoint wiring middleware, security, error envelopes, and routes."""

import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes_audit import router as audit_router
from app.api.routes_cases import router as cases_router
from app.api.schemas import ErrorEnvelope, HealthResponse
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_request_id, reset_request_id, set_request_id

logger = logging.getLogger(__name__)


def _error_response(
    *,
    status_code: int,
    error_code: str,
    message: str,
    details: object = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    req_id = get_request_id()
    body = ErrorEnvelope(
        error_code=error_code,
        message=message,
        details=details,
        request_id=req_id,
    ).model_dump(mode="json")
    resp_headers = dict(headers or {})
    if req_id and req_id != "-":
        resp_headers["X-Request-ID"] = req_id
    return JSONResponse(status_code=status_code, content=body, headers=resp_headers)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FinAudit FastAPI application instance."""
    resolved_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        configure_logging(resolved_settings.log_level)
        logger.info(
            "FinAudit API initialized",
            extra={
                "environment": resolved_settings.environment,
                "version": resolved_settings.app_version,
            },
        )
        yield

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings

    origins = [
        o.strip() for o in resolved_settings.cors_origins.split(",") if o and o.strip()
    ]
    if origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["X-API-Key", "Content-Type", "X-Request-ID"],
            expose_headers=["X-Request-ID"],
        )

    @application.middleware("http")
    async def request_id_and_size_middleware(request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid4().hex
        token = set_request_id(request_id)
        start_time = time.perf_counter()
        max_bytes = resolved_settings.max_request_bytes

        try:
            content_length = request.headers.get("content-length")
            if (
                content_length is not None
                and content_length.isdigit()
                and int(content_length) > max_bytes
            ):
                return _error_response(
                    status_code=413,
                    error_code="PAYLOAD_TOO_LARGE",
                    message=f"Request exceeds max_request_bytes={max_bytes}.",
                )
            if request.method in {"POST", "PUT", "PATCH"}:
                raw_body = await request.body()
                if len(raw_body) > max_bytes:
                    return _error_response(
                        status_code=413,
                        error_code="PAYLOAD_TOO_LARGE",
                        message=f"Request exceeds max_request_bytes={max_bytes}.",
                    )

            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.info(
                "Request completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
            return response
        except Exception:
            logger.exception(
                "Unhandled request error",
                extra={"method": request.method, "path": request.url.path},
            )
            raise
        finally:
            reset_request_id(token)

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "error_code" in exc.detail:
            return _error_response(
                status_code=exc.status_code,
                error_code=str(exc.detail["error_code"]),
                message=str(exc.detail.get("message", "HTTP error")),
                details=exc.detail.get("details"),
                headers=exc.headers,
            )
        return _error_response(
            status_code=exc.status_code,
            error_code=f"HTTP_{exc.status_code}",
            message=str(exc.detail),
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            status_code=422,
            error_code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=exc.errors(),
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return _error_response(
            status_code=500,
            error_code="INTERNAL_ERROR",
            message="An internal server error occurred.",
        )

    @application.get("/healthz", response_model=HealthResponse, tags=["system"])
    def healthz() -> HealthResponse:
        """Return service liveness status and configured application version."""
        return HealthResponse(status="ok", version=resolved_settings.app_version)

    application.include_router(audit_router)
    application.include_router(cases_router)
    return application


app = create_app()
