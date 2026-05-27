"""Shared pytest fixtures."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from fitness_digest.enums import SourceName
from fitness_digest.models import Article, ModelPricing, SourceConfig


@pytest.fixture()
def sample_article() -> Article:
    return Article(
        title="Test Article",
        url="https://example.com/article",
        published_at=datetime(2024, 1, 15, 12, 0, 0, tzinfo=UTC),
        source_name=SourceName.STRONGER_BY_SCIENCE,
        feed_summary="A test summary.",
        raw_content="This is the full article content with many words.",
    )


@pytest.fixture()
def sample_source_config() -> SourceConfig:
    return SourceConfig(
        key="stronger_by_science",
        display_name="Stronger by Science",
        feed_url="https://www.strongerbyscience.com/feed/",
        env_toggle="SOURCE_STRONGER_BY_SCIENCE_ENABLED",
    )


@pytest.fixture()
def cheap_pricing() -> ModelPricing:
    return ModelPricing(input_per_million=1.0, output_per_million=5.0)
