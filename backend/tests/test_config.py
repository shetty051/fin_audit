"""Unit tests for Pydantic Settings configuration loading and .env.example parity."""

from decimal import Decimal
from pathlib import Path

from app.core.config import BACKEND_DIR, Settings


def test_config_loads_defaults_and_env_overrides(monkeypatch) -> None:
    """Settings loads documented Path/limit/flag defaults and honors env var overrides."""
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("API_PORT", "9001")
    monkeypatch.setenv("BASE_CURRENCY", "INR")
    monkeypatch.setenv("ANNUAL_LIMIT_USD", "150000.00")
    monkeypatch.setenv("STRUCTURING_WINDOW_THRESHOLD_INR", "900000.00")
    monkeypatch.setenv("ENABLE_MCP_TOOLS", "true")
    monkeypatch.setenv("THRESHOLDS_FILE_PATH", str(BACKEND_DIR / "data" / "config" / "custom.json"))

    settings = Settings(_env_file=None)

    assert settings.environment == "staging"
    assert settings.api_port == 9001
    assert settings.base_currency == "INR"
    assert settings.annual_limit_usd == Decimal("150000.00")
    assert settings.structuring_window_threshold_inr == Decimal("900000.00")
    assert settings.enable_mcp_tools is True
    assert isinstance(settings.thresholds_file_path, Path)
    assert settings.thresholds_file_path.name == "custom.json"
    assert settings.gemini_model_id


def test_env_example_lists_all_settings_fields() -> None:
    """Every Settings field appears as a documented key in backend/.env.example."""
    env_example = (BACKEND_DIR / ".env.example").read_text(encoding="utf-8")
    defined_keys = {
        line.split("=", 1)[0].strip()
        for line in env_example.splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    }
    expected_keys = {name.upper() for name in Settings.model_fields}

    missing = expected_keys - defined_keys
    assert not missing, f"Missing keys in backend/.env.example: {sorted(missing)}"
