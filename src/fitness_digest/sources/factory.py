"""Source factory: constructs enabled Source instances from config and registry.

The factory is the single point of truth for which sources are active in a given
run. It combines three inputs:
  - Source configs from pyproject.toml (feed URLs, display names)
  - The class registry (custom implementations for non-RSS sources)
  - Runtime settings (which sources are toggled on/off)

No other module needs to be aware of how sources are constructed.
"""

from __future__ import annotations

import structlog

from fitness_digest.config import Settings, load_source_configs
from fitness_digest.enums import SourceName
from fitness_digest.models import SourceConfig
from fitness_digest.sources.base import Source
from fitness_digest.sources.registry import SOURCE_CLASS_REGISTRY
from fitness_digest.sources.rss import RSSSource

logger = structlog.get_logger()


def build_enabled_sources(settings: Settings) -> list[Source]:
    """Return a Source instance for every enabled source in the TOML config.

    Disabled sources are completely skipped — their feeds are never fetched.
    """
    source_configs: dict[SourceName, SourceConfig] = load_source_configs()
    enabled: list[Source] = []

    for source_name, config in source_configs.items():
        if not settings.is_source_enabled(source_name):
            logger.info("source_disabled", source=source_name.value)
            continue

        cls: type[Source] = SOURCE_CLASS_REGISTRY.get(source_name, RSSSource)
        source: Source = cls(source_name, config, settings)  # type: ignore[call-arg]
        enabled.append(source)
        logger.info("source_enabled", source=source_name.value, feed_url=config.feed_url)

    return enabled


def list_sources(settings: Settings) -> list[tuple[str, bool]]:
    """Return (display_name, is_enabled) pairs for all configured sources."""
    source_configs: dict[SourceName, SourceConfig] = load_source_configs()
    result: list[tuple[str, bool]] = []
    for source_name, config in source_configs.items():
        result.append((config.display_name, settings.is_source_enabled(source_name)))
    return result
