"""Integration tests for the FastAPI /healthz endpoint and request-ID middleware."""

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import Settings


def test_healthz_returns_ok_and_configured_version() -> None:
    """GET /healthz returns status='ok', configured version, and echoes X-Request-ID."""
    settings = Settings(_env_file=None, app_version="0.1.0-test")
    client = TestClient(create_app(settings=settings))

    response = client.get("/healthz", headers={"X-Request-ID": "req-health-123"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0-test"}
    assert response.headers["X-Request-ID"] == "req-health-123"
