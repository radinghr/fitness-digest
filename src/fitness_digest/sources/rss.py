"""RSS/Atom source implementation.

A single class handles all five configured sources because feedparser normalises
both RSS 2.0 and Atom transparently. The only thing that varies per source is
the feed URL and the source name, both of which come from SourceConfig.

Sources never fetch full article HTML — they only parse the feed and yield
lightweight Article instances. Full-text extraction is a separate module.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import feedparser  # type: ignore[import-untyped]
import httpx
import structlog

from fitness_digest.config import Settings
from fitness_digest.enums import SourceName
from fitness_digest.models import Article, SourceConfig
from fitness_digest.retry import call_with_retry
from fitness_digest.sources.base import Source

logger = structlog.get_logger()


class RSSSource(Source):
    """Fetches and parses an RSS or Atom feed, yielding recent Article instances."""

    def __init__(
        self,
        source_name: SourceName,
        config: SourceConfig,
        settings: Settings,
    ) -> None:
        self._source_name = source_name
        self._config = config
        self._settings = settings
        self._log = logger.bind(source=source_name.value)

    @property
    def source_name(self) -> SourceName:
        return self._source_name

    def fetch(self, lookback_days: int | None) -> Iterator[Article]:
        """Fetch the feed and yield articles, optionally filtered by date."""
        from datetime import timedelta

        cutoff = (datetime.now(UTC) - timedelta(days=lookback_days)) if lookback_days is not None else None
        self._log.info("source_fetch_started", feed_url=self._config.feed_url)

        try:
            feed_text = call_with_retry(
                self._fetch_feed,
                self._settings.max_retries,
                self._settings.retry_base_delay_seconds,
            )
        except Exception as exc:
            self._log.error(
                "source_fetch_failed",
                feed_url=self._config.feed_url,
                exception_type=type(exc).__name__,
                exception_message=str(exc),
            )
            return

        feed: Any = feedparser.parse(feed_text)
        entries: list[Any] = feed.get("entries", [])
        self._log.info("source_fetch_complete", entry_count=len(entries))

        # Collect all in-window candidates, then sort and cap.
        # Sorting by published_at descending (most recent first) ensures that when
        # a source publishes many articles in the window we keep the newest ones,
        # not whichever happened to appear first in the feed.
        candidates: list[Article] = []
        for entry in entries:
            article = self._parse_entry(entry, cutoff)
            if article is not None:
                candidates.append(article)

        limit = (
            self._config.max_articles
            if self._config.max_articles is not None
            else self._settings.max_articles_per_source
        )
        candidates.sort(key=lambda a: a.published_at, reverse=True)

        self._log.info(
            "source_articles_selected",
            candidates=len(candidates),
            limit=limit,
            selected=min(len(candidates), limit),
        )
        yield from candidates[:limit]

    def _fetch_feed(self) -> str:
        with httpx.Client(
            headers={"User-Agent": self._settings.http_user_agent},
            follow_redirects=True,
            timeout=30.0,
        ) as client:
            response = client.get(self._config.feed_url)
            response.raise_for_status()
            return response.text

    def _parse_entry(self, entry: Any, cutoff: datetime | None) -> Article | None:
        title: str = str(entry.get("title", "")).strip()
        link: str = str(entry.get("link", "")).strip()
        summary: str = str(entry.get("summary", "")).strip()

        if not link:
            return None

        for pattern in self._config.url_exclude_patterns:
            if pattern in link:
                return None

        published_at = _parse_date(entry)
        if cutoff is not None and published_at < cutoff:
            return None

        return Article(
            title=title,
            url=link,
            published_at=published_at,
            source_name=self._source_name,
            feed_summary=summary,
        )


def _parse_date(entry: Any) -> datetime:
    """Extract and normalise the publication timestamp to UTC.

    feedparser pre-parses timestamps into time.struct_time tuples in UTC
    (published_parsed / updated_parsed). We prefer those over the raw string
    because the struct_time is already normalised. Fall back to string parsing
    via dateutil if neither parsed field is present.
    """
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed is not None:
        # feedparser guarantees struct_time is UTC when timezone info was present.
        # Explicit unpacking avoids mypy confusion with *tuple slicing.
        return datetime(parsed[0], parsed[1], parsed[2], parsed[3], parsed[4], parsed[5], tzinfo=UTC)

    date_str: str | None = entry.get("published") or entry.get("updated")
    if date_str:
        try:
            from dateutil import parser as dateutil_parser
            from dateutil import tz

            dt: datetime = dateutil_parser.parse(date_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=tz.UTC)
            return dt.astimezone(UTC)
        except Exception:
            pass

    return datetime.now(UTC)
