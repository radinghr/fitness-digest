"""Structured data types used throughout the pipeline."""

from dataclasses import dataclass, field
from datetime import datetime

from fitness_digest.enums import SourceName


@dataclass
class Article:
    """An article fetched from an RSS feed. raw_content is populated by the extraction module."""

    title: str
    url: str
    published_at: datetime
    source_name: SourceName
    feed_summary: str
    raw_content: str | None = None


@dataclass
class SourceConfig:
    """Configuration for a single source, loaded from pyproject.toml."""

    key: str
    display_name: str
    feed_url: str
    env_toggle: str
    max_articles: int | None = None  # None means "use global MAX_ARTICLES_PER_SOURCE"
    url_exclude_patterns: list[str] = field(default_factory=list)


@dataclass
class ModelPricing:
    """Per-model token pricing in USD per 1 million tokens, loaded from pyproject.toml."""

    input_per_million: float
    output_per_million: float

    def estimate_input_cost(self, input_tokens: int) -> float:
        """Estimate cost from input tokens only — used for the pre-call cap check."""
        return (input_tokens / 1_000_000) * self.input_per_million

    def compute_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Compute actual cost from real token counts returned by the API."""
        return (input_tokens / 1_000_000) * self.input_per_million + (
            output_tokens / 1_000_000
        ) * self.output_per_million


@dataclass
class SummaryResult:
    """The result of summarizing a single article, including token accounting."""

    article: Article
    summary: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
