"""Unit tests for configuration loading: valid input, missing secrets, invalid values."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fitness_digest.config import Settings, load_model_pricing, load_source_configs
from fitness_digest.enums import SourceName

REQUIRED_ENV = {
    "ANTHROPIC_API_KEY": "test-key",
    "TELEGRAM_BOT_TOKEN": "test-token",
    "TELEGRAM_CHANNEL_ID": "@testchannel",
    "DATABASE_URL": "postgresql://user:pass@localhost/testdb",
}


def test_valid_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    settings = Settings()
    assert settings.anthropic_api_key == "test-key"
    assert settings.lookback_days == 7
    assert settings.cost_cap_usd == 1.00
    assert settings.max_retries == 3


def test_missing_required_secret_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ValidationError):
        # _env_file=None prevents pydantic-settings from reading a .env file on
        # disk that could supply the deleted variable and mask the missing-secret error.
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_missing_telegram_bot_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_missing_database_url_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_invalid_lookback_days_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("LOOKBACK_DAYS", "0")
    with pytest.raises(ValidationError):
        Settings()


def test_source_toggle_override(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("SOURCE_RUNNERS_WORLD_ENABLED", "false")
    settings = Settings()
    assert not settings.is_source_enabled(SourceName.RUNNERS_WORLD)
    assert settings.is_source_enabled(SourceName.STRONGER_BY_SCIENCE)


def test_sqlalchemy_url_conversion(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    settings = Settings()
    url = settings.sqlalchemy_database_url()
    assert url.startswith("postgresql+psycopg://")


def test_sqlalchemy_url_postgres_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@host/db")
    settings = Settings()
    assert settings.sqlalchemy_database_url().startswith("postgresql+psycopg://")


def test_load_source_configs_returns_all_five() -> None:
    configs = load_source_configs()
    assert len(configs) == 5
    assert SourceName.STRONGER_BY_SCIENCE in configs
    assert SourceName.HARVARD_HEALTH in configs


def test_load_model_pricing_haiku() -> None:
    pricing = load_model_pricing("claude-haiku-4-5-20251001")
    assert pricing.input_per_million == 1.0
    assert pricing.output_per_million == 5.0


def test_load_model_pricing_unknown_raises() -> None:
    with pytest.raises(ValueError, match="No pricing entry"):
        load_model_pricing("claude-nonexistent-9")


def test_max_articles_per_source_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    settings = Settings()  # type: ignore[call-arg]
    assert settings.max_articles_per_source == 5


def test_max_articles_per_source_override(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MAX_ARTICLES_PER_SOURCE", "10")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.max_articles_per_source == 10


def test_max_articles_per_source_invalid_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MAX_ARTICLES_PER_SOURCE", "0")
    with pytest.raises(ValidationError):
        Settings()  # type: ignore[call-arg]


def test_source_config_max_articles_none_by_default() -> None:
    """TOML source blocks without max_articles result in None (falls back to global)."""
    configs = load_source_configs()
    for config in configs.values():
        assert config.max_articles is None
