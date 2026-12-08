"""FastAPI application entrypoint and health-check endpoint.

This module builds the FinAudit HTTP service, wires environment configuration
and structured JSON logging, attaches per-request ID tracking middleware, and
exposes the `/healthz` liveness endpoint.
"""

import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, reset_request_id, set_request_id

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    """Schema returned by the /healthz liveness probe."""

    status: str
    version: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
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

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid4().hex
        token = set_request_id(request_id)
        start_time = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "Unhandled request error",
                extra={"method": request.method, "path": request.url.path},
            )
            reset_request_id(token)
            raise

        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "Request completed",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        reset_request_id(token)
        return response

    @application.get("/healthz", response_model=HealthResponse, tags=["system"])
    def healthz() -> HealthResponse:
        """Return service liveness status and configured application version."""
        return HealthResponse(status="ok", version=resolved_settings.app_version)

    return application


app = create_app()
