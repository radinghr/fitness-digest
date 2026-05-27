"""Abstract base class for all content sources.

Every source must implement this interface. The factory pattern relies on this
uniform contract: the pipeline calls source.fetch() and receives Articles without
knowing or caring which publication it's talking to.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator

from fitness_digest.enums import SourceName
from fitness_digest.models import Article


class Source(ABC):
    """Abstract base for all content sources (RSS, API, etc.)."""

    @property
    @abstractmethod
    def source_name(self) -> SourceName:
        """The enum identity of this source."""
        ...

    @abstractmethod
    def fetch(self, lookback_days: int | None) -> Iterator[Article]:
        """Yield Article objects, sorted newest-first, capped at max_articles.

        lookback_days: only include articles published within this many days.
            Pass None to skip the date filter and return the most recent
            articles regardless of age (used as a fallback when the window
            yields nothing new).

        raw_content is NOT populated here — full-text extraction is handled
        by the extraction module after deduplication so we never fetch content
        for articles we've already processed.
        """
        ...
