"""Harvard Health Blog source — HTML scraper since no RSS feed is published.

The blog at health.harvard.edu/blog does not expose an RSS or Atom feed.
This source fetches the listing page and parses article links, titles, and
publication dates directly from the HTML.

Expected article card structure:
    <a href="/blog/<slug>"><h3>Article Title</h3></a>
    Published Month DD, YYYY
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser

import httpx
import structlog
from dateutil import parser as dateutil_parser
from dateutil import tz

from fitness_digest.config import Settings
from fitness_digest.enums import SourceName
from fitness_digest.models import Article, SourceConfig
from fitness_digest.retry import call_with_retry
from fitness_digest.sources.base import Source

logger = structlog.get_logger()

_BLOG_BASE = "https://www.health.harvard.edu"
_ARTICLE_HREF_RE = re.compile(r"/blog/[^/\s\"']+")


class _BlogListingParser(HTMLParser):
    """Extract (url, title, date_str) triples from the Harvard Health blog listing page.

    Relies on the repeating card pattern:
        <a href="/blog/<slug>"><h3>Title</h3></a>
        Published Month DD, YYYY
    """

    def __init__(self) -> None:
        super().__init__()
        self.articles: list[tuple[str, str, str]] = []
        self._a_depth: int = 0
        self._blog_link_open_depth: int = 0
        self._in_h3: bool = False
        self._current_href: str = ""
        self._current_title_parts: list[str] = []
        self._expect_date: bool = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._a_depth += 1
            href = dict(attrs).get("href", "") or ""
            # Only activate on blog article links (not topic/author links)
            if self._blog_link_open_depth == 0 and _ARTICLE_HREF_RE.fullmatch(href):
                self._blog_link_open_depth = self._a_depth
                self._current_href = href
                self._current_title_parts = []
                self._expect_date = False
        elif tag == "h3" and self._blog_link_open_depth > 0:
            self._in_h3 = True
        elif self._expect_date:
            # Any HTML element before we see the date text resets the state
            self._expect_date = False

    def handle_endtag(self, tag: str) -> None:
        if tag == "h3":
            self._in_h3 = False
        elif tag == "a":
            if self._blog_link_open_depth > 0 and self._a_depth == self._blog_link_open_depth:
                title = "".join(self._current_title_parts).strip()
                if title:
                    self._expect_date = True
                self._blog_link_open_depth = 0
            self._a_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_h3:
            self._current_title_parts.append(data)
        elif self._expect_date:
            clean = data.strip()
            if not clean:
                return
            if clean.startswith("Published "):
                date_str = clean[10:].strip()
                full_url = _BLOG_BASE + self._current_href
                title = "".join(self._current_title_parts).strip()
                if title and date_str:
                    self.articles.append((full_url, title, date_str))
            self._expect_date = False
            self._current_href = ""
            self._current_title_parts = []


def _parse_date_str(date_str: str) -> datetime:
    """Parse 'Month DD, YYYY' to a UTC-aware datetime, defaulting to now on failure."""
    try:
        dt: datetime = dateutil_parser.parse(date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz.UTC)
        return dt.astimezone(UTC)
    except Exception:
        return datetime.now(UTC)


class HarvardHealthSource(Source):
    """Fetches recent articles by scraping the Harvard Health Blog listing page."""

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
        """Scrape the blog listing and yield articles, optionally filtered by date."""
        cutoff = (datetime.now(UTC) - timedelta(days=lookback_days)) if lookback_days is not None else None
        self._log.info("source_fetch_started", feed_url=self._config.feed_url)

        try:
            html_text = call_with_retry(
                self._fetch_page,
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

        parser = _BlogListingParser()
        parser.feed(html_text)
        entries = parser.articles
        self._log.info("source_fetch_complete", entry_count=len(entries))

        candidates: list[Article] = []
        for url, title, date_str in entries:
            published_at = _parse_date_str(date_str)
            if cutoff is not None and published_at < cutoff:
                continue
            candidates.append(
                Article(
                    title=title,
                    url=url,
                    published_at=published_at,
                    source_name=self._source_name,
                    feed_summary="",
                )
            )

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

    def _fetch_page(self) -> str:
        with httpx.Client(
            headers={"User-Agent": self._settings.http_user_agent},
            follow_redirects=True,
            timeout=30.0,
        ) as client:
            response = client.get(self._config.feed_url)
            response.raise_for_status()
            return response.text
