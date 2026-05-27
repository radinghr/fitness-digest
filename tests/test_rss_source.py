"""Unit tests for RSSSource article sorting and per-source limiting.

All network calls are mocked — no real HTTP requests are made.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from fitness_digest.config import Settings
from fitness_digest.enums import SourceName
from fitness_digest.models import SourceConfig
from fitness_digest.sources.rss import RSSSource

REQUIRED_ENV = {
    "ANTHROPIC_API_KEY": "test-key",
    "TELEGRAM_BOT_TOKEN": "test-token",
    "TELEGRAM_CHANNEL_ID": "@testchannel",
    "DATABASE_URL": "postgresql://u:p@host/db",
}

_RSS_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Test Feed</title>
    {items}
  </channel>
</rss>"""

_ITEM_TEMPLATE = """<item>
  <title>{title}</title>
  <link>{url}</link>
  <pubDate>{pub_date}</pubDate>
  <description>Summary of {title}</description>
</item>"""


def _make_settings(
    monkeypatch: pytest.MonkeyPatch, overrides: dict[str, str] | None = None
) -> Settings:
    for k, v in REQUIRED_ENV.items():
        monkeypatch.setenv(k, v)
    for k, v in (overrides or {}).items():
        monkeypatch.setenv(k, v)
    return Settings()  # type: ignore[call-arg]


def _rss_pub_date(dt: datetime) -> str:
    """Format a datetime as an RFC 2822 pubDate string."""
    return dt.strftime("%a, %d %b %Y %H:%M:%S +0000")


def _build_feed(articles: list[tuple[str, str, datetime]]) -> str:
    """Build a minimal RSS feed from (title, url, published_at) tuples."""
    items = "\n".join(
        _ITEM_TEMPLATE.format(title=t, url=u, pub_date=_rss_pub_date(d))
        for t, u, d in articles
    )
    return _RSS_TEMPLATE.format(items=items)


def _make_source(
    settings: Settings,
    max_articles: int | None = None,
) -> RSSSource:
    config = SourceConfig(
        key="stronger_by_science",
        display_name="Stronger by Science",
        feed_url="https://www.strongerbyscience.com/feed/",
        env_toggle="SOURCE_STRONGER_BY_SCIENCE_ENABLED",
        max_articles=max_articles,
    )
    return RSSSource(SourceName.STRONGER_BY_SCIENCE, config, settings)


class TestArticleLimiting:
    def test_returns_at_most_global_limit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """With 10 articles in the feed and MAX_ARTICLES_PER_SOURCE=5, only 5 are yielded."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "5"})
        now = datetime.now(UTC)
        feed_data = [
            (f"Article {i}", f"https://example.com/{i}", now - timedelta(hours=i))
            for i in range(10)
        ]
        feed_xml = _build_feed(feed_data)
        source = _make_source(settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=7))

        assert len(articles) == 5

    def test_per_source_max_overrides_global(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """SourceConfig.max_articles=2 overrides global MAX_ARTICLES_PER_SOURCE=5."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "5"})
        now = datetime.now(UTC)
        feed_data = [
            (f"Article {i}", f"https://example.com/{i}", now - timedelta(hours=i))
            for i in range(8)
        ]
        feed_xml = _build_feed(feed_data)
        source = _make_source(settings, max_articles=2)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=7))

        assert len(articles) == 2

    def test_sorted_most_recent_first(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Articles are returned in descending published_at order (newest first)."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "10"})
        now = datetime.now(UTC)
        # Feed order is intentionally scrambled to prove sorting is applied
        feed_data = [
            ("Old Article", "https://example.com/old", now - timedelta(days=3)),
            ("Newest Article", "https://example.com/newest", now - timedelta(hours=1)),
            ("Middle Article", "https://example.com/middle", now - timedelta(days=1)),
        ]
        feed_xml = _build_feed(feed_data)
        source = _make_source(settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=7))

        assert len(articles) == 3
        assert articles[0].url == "https://example.com/newest"
        assert articles[1].url == "https://example.com/middle"
        assert articles[2].url == "https://example.com/old"

    def test_limit_keeps_newest_when_feed_exceeds_cap(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When the feed has more articles than the cap, the N most recent are kept."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "3"})
        now = datetime.now(UTC)
        feed_data = [
            (f"Article {i}", f"https://example.com/{i}", now - timedelta(hours=i))
            for i in range(10)
        ]
        feed_xml = _build_feed(feed_data)
        source = _make_source(settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=7))

        assert len(articles) == 3
        # Article 0 is the newest (0 hours ago), then 1, then 2
        assert articles[0].url == "https://example.com/0"
        assert articles[1].url == "https://example.com/1"
        assert articles[2].url == "https://example.com/2"

    def test_fewer_articles_than_limit_returns_all(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """If the feed has 2 articles and the limit is 5, both are returned."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "5"})
        now = datetime.now(UTC)
        feed_data = [
            ("Article A", "https://example.com/a", now - timedelta(hours=1)),
            ("Article B", "https://example.com/b", now - timedelta(hours=2)),
        ]
        feed_xml = _build_feed(feed_data)
        source = _make_source(settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=7))

        assert len(articles) == 2

    def test_lookback_window_applied_before_limit(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Articles outside the lookback window are excluded before the cap is applied."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "5"})
        now = datetime.now(UTC)
        feed_data = [
            ("Recent", "https://example.com/recent", now - timedelta(days=1)),
            ("Old", "https://example.com/old", now - timedelta(days=10)),
            ("Also Recent", "https://example.com/also-recent", now - timedelta(days=2)),
        ]
        feed_xml = _build_feed(feed_data)
        source = _make_source(settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=7))

        urls = [a.url for a in articles]
        assert "https://example.com/old" not in urls
        assert len(articles) == 2

    def test_empty_feed_returns_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        settings = _make_settings(monkeypatch)
        feed_xml = _build_feed([])
        source = _make_source(settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=7))

        assert articles == []

    def test_fetch_failure_returns_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A failed feed fetch yields zero articles instead of raising."""
        import httpx

        settings = _make_settings(monkeypatch)
        source = _make_source(settings)

        with patch(
            "fitness_digest.sources.rss.call_with_retry",
            side_effect=httpx.ConnectError("refused"),
        ):
            articles = list(source.fetch(lookback_days=7))

        assert articles == []


class TestFallbackFetch:
    def test_none_lookback_returns_all_entries(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """fetch(None) returns all entries regardless of age, still capped at the limit."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "5"})
        now = datetime.now(UTC)
        # Mix of recent and very old articles
        feed_data = [
            ("New", "https://example.com/new", now - timedelta(days=1)),
            ("Old", "https://example.com/old", now - timedelta(days=60)),
            ("Ancient", "https://example.com/ancient", now - timedelta(days=365)),
        ]
        feed_xml = _build_feed(feed_data)
        source = _make_source(settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=None))

        urls = [a.url for a in articles]
        # All three returned — no date cutoff applied
        assert "https://example.com/old" in urls
        assert "https://example.com/ancient" in urls
        assert len(articles) == 3

    def test_none_lookback_still_respects_limit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """fetch(None) still caps at MAX_ARTICLES_PER_SOURCE."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "3"})
        now = datetime.now(UTC)
        feed_data = [
            (f"Article {i}", f"https://example.com/{i}", now - timedelta(days=i * 10))
            for i in range(10)
        ]
        feed_xml = _build_feed(feed_data)
        source = _make_source(settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=None))

        assert len(articles) == 3
        # Newest first
        assert articles[0].url == "https://example.com/0"

    def test_url_exclusion_applied_in_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """url_exclude_patterns is still applied when lookback_days is None."""
        settings = _make_settings(monkeypatch, {"MAX_ARTICLES_PER_SOURCE": "5"})
        now = datetime.now(UTC)
        feed_data = [
            ("Gear guide", "https://example.com/gear/best-shoes", now - timedelta(days=1)),
            ("Training", "https://example.com/training/intervals", now - timedelta(days=2)),
        ]
        feed_xml = _build_feed(feed_data)
        from fitness_digest.models import SourceConfig

        config = SourceConfig(
            key="runners_world",
            display_name="Runner's World",
            feed_url="https://www.runnersworld.com/rss/all.xml/",
            env_toggle="SOURCE_RUNNERS_WORLD_ENABLED",
            url_exclude_patterns=["/gear/"],
        )
        source = RSSSource(SourceName.STRONGER_BY_SCIENCE, config, settings)

        with patch("fitness_digest.sources.rss.call_with_retry", return_value=feed_xml):
            articles = list(source.fetch(lookback_days=None))

        urls = [a.url for a in articles]
        assert "https://example.com/gear/best-shoes" not in urls
        assert "https://example.com/training/intervals" in urls
