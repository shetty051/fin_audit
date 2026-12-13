"""API-key authentication (read vs write), rate limiting, and error helpers."""

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Any, Literal

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from app.core.config import Settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


class ApiHttpError(HTTPException):
    """HTTPException carrying structured error_code and details for ErrorEnvelope."""

    def __init__(
        self,
        *,
        status_code: int,
        error_code: str,
        message: str,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            status_code=status_code,
            detail={"error_code": error_code, "message": message, "details": details},
            headers=headers,
        )


def reset_rate_limiter() -> None:
    """Clear in-memory rate-limit counters (intended for tests)."""
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def get_app_settings(request: Request) -> Settings:
    """Read application Settings attached during `create_app()`."""
    return request.app.state.settings


def _parse_keys(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item and item.strip()]


def _constant_time_match(candidate: str, configured_keys: list[str]) -> bool:
    """Compare candidate against all keys without short-circuiting on first hit."""
    matched = False
    for key in configured_keys:
        if secrets.compare_digest(candidate, key):
            matched = True
    return matched


def _check_rate_limit(api_key: str, settings: Settings) -> None:
    bucket_id = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    now = time.monotonic()
    cutoff = now - float(settings.rate_limit_window_seconds)
    with _RATE_LOCK:
        bucket = _RATE_BUCKETS[bucket_id]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= settings.rate_limit_per_minute:
            raise ApiHttpError(
                status_code=429,
                error_code="RATE_LIMITED",
                message=(
                    f"Rate limit exceeded ({settings.rate_limit_per_minute} requests per "
                    f"{settings.rate_limit_window_seconds}s)."
                ),
                headers={"Retry-After": str(settings.rate_limit_window_seconds)},
            )
        bucket.append(now)


def _authorize(
    request: Request,
    api_key: str | None,
    required_scope: Literal["read", "write"],
) -> str:
    settings: Settings = get_app_settings(request)
    if not api_key:
        raise ApiHttpError(
            status_code=401,
            error_code="UNAUTHORIZED",
            message="Missing X-API-Key header.",
        )

    write_keys = _parse_keys(settings.api_write_keys)
    read_keys = _parse_keys(settings.api_read_keys)

    is_write = _constant_time_match(api_key, write_keys)
    is_read = _constant_time_match(api_key, read_keys)
    if not is_write and not is_read:
        raise ApiHttpError(
            status_code=401,
            error_code="UNAUTHORIZED",
            message="Invalid X-API-Key credential.",
        )

    if required_scope == "write" and not is_write:
        raise ApiHttpError(
            status_code=403,
            error_code="FORBIDDEN",
            message="Write privileges required for this endpoint.",
        )

    _check_rate_limit(api_key, settings)
    return "write" if is_write else "read"


def require_read_key(
    request: Request,
    api_key: str | None = Security(api_key_header),
) -> str:
    """FastAPI dependency permitting valid read-only or write API keys."""
    return _authorize(request, api_key, "read")


def require_write_key(
    request: Request,
    api_key: str | None = Security(api_key_header),
) -> str:
    """FastAPI dependency permitting only valid write API keys."""
    return _authorize(request, api_key, "write")


ReadAuth = Depends(require_read_key)
WriteAuth = Depends(require_write_key)
