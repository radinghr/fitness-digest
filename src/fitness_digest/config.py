"""Configuration loading from environment variables and pyproject.toml.

Runtime tunables come from env vars (via pydantic-settings).
Source definitions and model pricing come from pyproject.toml so that
adding a new source or adjusting pricing never requires editing Python source.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from fitness_digest.enums import SourceName
from fitness_digest.models import ModelPricing, SourceConfig


def _find_pyproject() -> Path:
    """Locate pyproject.toml, preferring CWD then walking up from the package file.

    This supports both `uv run` (CWD = project root) and development installs
    where the package lives under src/.
    """
    cwd_candidate = Path.cwd() / "pyproject.toml"
    if cwd_candidate.exists():
        return cwd_candidate
    # src layout: src/fitness_digest/config.py → parent.parent.parent = project root
    pkg_candidate = Path(__file__).parent.parent.parent / "pyproject.toml"
    if pkg_candidate.exists():
        return pkg_candidate
    raise FileNotFoundError(
        "pyproject.toml not found. Run fitness-digest from the project root directory."
    )


def _load_pyproject() -> dict[str, Any]:
    path = _find_pyproject()
    with open(path, "rb") as f:
        data: dict[str, Any] = tomllib.load(f)
    return data


def load_model_pricing(model_name: str) -> ModelPricing:
    """Read per-model token pricing from pyproject.toml.

    Raises ValueError if the model has no pricing entry — this is intentional:
    running with an unconfigured model should fail loudly rather than silently
    allowing unbounded spend.
    """
    data = _load_pyproject()
    pricing_section: dict[str, Any] = (
        data.get("tool", {}).get("fitness-digest", {}).get("model_pricing", {})
    )
    if model_name not in pricing_section:
        raise ValueError(
            f"No pricing entry for model '{model_name}' in pyproject.toml. "
            "Add an entry under [tool.fitness-digest.model_pricing.<model-name>]."
        )
    entry: dict[str, Any] = pricing_section[model_name]
    return ModelPricing(
        input_per_million=float(entry["input_per_million"]),
        output_per_million=float(entry["output_per_million"]),
    )


def load_source_configs() -> dict[SourceName, SourceConfig]:
    """Load all source definitions from pyproject.toml.

    Only sources whose TOML key matches a SourceName enum value are loaded.
    Unknown keys are silently skipped so that removing a source from the enum
    doesn't crash if the TOML block is left behind.
    """
    data = _load_pyproject()
    sources_section: dict[str, Any] = (
        data.get("tool", {}).get("fitness-digest", {}).get("sources", {})
    )
    result: dict[SourceName, SourceConfig] = {}
    for key, entry in sources_section.items():
        try:
            source_name = SourceName(key)
        except ValueError:
            continue
        raw_max: int | None = int(entry["max_articles"]) if "max_articles" in entry else None
        raw_patterns = entry.get("url_exclude_patterns", [])
        url_exclude_patterns = [str(p) for p in raw_patterns] if isinstance(raw_patterns, list) else []
        result[source_name] = SourceConfig(
            key=key,
            display_name=str(entry["display_name"]),
            feed_url=str(entry["feed_url"]),
            env_toggle=str(entry["env_toggle"]),
            max_articles=raw_max,
            url_exclude_patterns=url_exclude_patterns,
        )
    return result


class Settings(BaseSettings):
    """All runtime configuration, validated at startup from environment variables.

    Missing required secrets (anthropic_api_key, telegram_bot_token,
    telegram_channel_id, database_url) raise a ValidationError immediately —
    not mid-pipeline — so the operator gets a clear, structured error.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Required secrets — no defaults; absence is a hard startup error
    anthropic_api_key: str
    telegram_bot_token: str
    telegram_channel_id: str
    database_url: str

    # Tunable parameters with defaults matching README documentation
    lookback_days: int = Field(default=7, ge=1)
    anthropic_model: str = Field(default="claude-haiku-4-5-20251001")
    cost_cap_usd: float = Field(default=1.00, gt=0)
    max_article_words: int = Field(default=3000, ge=100)
    max_retries: int = Field(default=3, ge=0)
    retry_base_delay_seconds: float = Field(default=2.0, ge=0.1)
    telegram_message_delay_seconds: float = Field(default=1.0, ge=0.0)
    http_user_agent: str = Field(
        default="fitness-digest/0.1 (+https://github.com/radin/fitness-digest)"
    )
    max_articles_per_source: int = Field(default=5, ge=1)

    # Per-source enable/disable toggles
    source_stronger_by_science_enabled: bool = Field(default=True)
    source_barbell_medicine_enabled: bool = Field(default=True)
    source_runners_world_enabled: bool = Field(default=True)
    source_precision_nutrition_enabled: bool = Field(default=True)
    source_harvard_health_enabled: bool = Field(default=True)

    def is_source_enabled(self, source_name: SourceName) -> bool:
        """Return whether a given source is toggled on."""
        toggle_map: dict[SourceName, bool] = {
            SourceName.STRONGER_BY_SCIENCE: self.source_stronger_by_science_enabled,
            SourceName.BARBELL_MEDICINE: self.source_barbell_medicine_enabled,
            SourceName.RUNNERS_WORLD: self.source_runners_world_enabled,
            SourceName.PRECISION_NUTRITION: self.source_precision_nutrition_enabled,
            SourceName.HARVARD_HEALTH: self.source_harvard_health_enabled,
        }
        return toggle_map[source_name]

    def sqlalchemy_database_url(self) -> str:
        """Convert DATABASE_URL to the postgresql+psycopg scheme for SQLAlchemy + psycopg3."""
        url = self.database_url
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url
