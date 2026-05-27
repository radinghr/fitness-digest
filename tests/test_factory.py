"""Unit tests for the source factory: registration, enable/disable behaviour."""

from __future__ import annotations

import pytest

from fitness_digest.config import Settings
from fitness_digest.enums import SourceName
from fitness_digest.sources.factory import build_enabled_sources, list_sources
from fitness_digest.sources.rss import RSSSource

REQUIRED_ENV = {
    "ANTHROPIC_API_KEY": "test-key",
    "TELEGRAM_BOT_TOKEN": "test-token",
    "TELEGRAM_CHANNEL_ID": "@testchannel",
    "DATABASE_URL": "postgresql://user:pass@localhost/testdb",
}


def _make_settings(monkeypatch: pytest.MonkeyPatch, overrides: dict[str, str] | None = None) -> Settings:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    for k, v in (overrides or {}).items():
        monkeypatch.setenv(k, v)
    return Settings()


def test_all_sources_enabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _make_settings(monkeypatch)
    sources = build_enabled_sources(settings)
    assert len(sources) == 5


def test_disabled_source_excluded(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _make_settings(
        monkeypatch,
        {"SOURCE_RUNNERS_WORLD_ENABLED": "false"},
    )
    sources = build_enabled_sources(settings)
    source_names = [s.source_name for s in sources]
    assert SourceName.RUNNERS_WORLD not in source_names
    assert len(sources) == 4


def test_all_sources_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    overrides = {
        "SOURCE_STRONGER_BY_SCIENCE_ENABLED": "false",
        "SOURCE_BARBELL_MEDICINE_ENABLED": "false",
        "SOURCE_RUNNERS_WORLD_ENABLED": "false",
        "SOURCE_PRECISION_NUTRITION_ENABLED": "false",
        "SOURCE_HARVARD_HEALTH_ENABLED": "false",
    }
    settings = _make_settings(monkeypatch, overrides)
    sources = build_enabled_sources(settings)
    assert sources == []


def test_rss_sources_are_rss_instances(monkeypatch: pytest.MonkeyPatch) -> None:
    from fitness_digest.enums import SourceName
    from fitness_digest.sources.harvard_health import HarvardHealthSource

    settings = _make_settings(monkeypatch)
    sources = build_enabled_sources(settings)
    for source in sources:
        if source.source_name == SourceName.HARVARD_HEALTH:
            assert isinstance(source, HarvardHealthSource)
        else:
            assert isinstance(source, RSSSource)


def test_list_sources_returns_all(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _make_settings(monkeypatch)
    result = list_sources(settings)
    assert len(result) == 5
    assert all(isinstance(name, str) for name, _ in result)
    assert all(isinstance(enabled, bool) for _, enabled in result)


def test_list_sources_reflects_toggle(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _make_settings(
        monkeypatch,
        {"SOURCE_HARVARD_HEALTH_ENABLED": "false"},
    )
    result = list_sources(settings)
    status = dict(result)
    assert status["Harvard Health Blog"] is False
    assert status["Stronger by Science"] is True


def test_source_names_match_enum(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _make_settings(monkeypatch)
    sources = build_enabled_sources(settings)
    for source in sources:
        assert isinstance(source.source_name, SourceName)
