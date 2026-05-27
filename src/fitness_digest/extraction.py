"""Full-article content extraction.

After the source layer yields lightweight Article objects (title, URL, no body),
this module fetches the full page and strips it down to clean article text using
trafilatura. Extraction is separated from sourcing so that:
  - A failed extraction drops only that article, not the whole source.
  - The retry logic is reused identically across all sources.
  - Sources stay free of per-site HTML knowledge.
"""

from __future__ import annotations

import httpx
import structlog
import trafilatura

from fitness_digest.config import Settings
from fitness_digest.models import Article
from fitness_digest.retry import call_with_retry

logger = structlog.get_logger()


def extract_article_content(article: Article, settings: Settings) -> Article | None:
    """Fetch and extract clean text for article.url.

    Returns the same Article with raw_content populated on success.
    Returns None if fetching or extraction fails after all retries — the caller
    must treat None as a signal to drop the article entirely.
    """
    log = logger.bind(url=article.url, source=article.source_name.value)
    log.info("extraction_started")

    try:
        html = call_with_retry(
            lambda: _fetch_html(article.url, settings),
            settings.max_retries,
            settings.retry_base_delay_seconds,
        )
    except Exception as exc:
        log.error(
            "extraction_fetch_failed",
            exception_type=type(exc).__name__,
            exception_message=str(exc),
        )
        return None

    text = trafilatura.extract(
        html,
        include_comments=False,
        include_tables=False,
        no_fallback=False,
    )

    if not text:
        log.warning("extraction_no_content")
        return None

    truncated = _truncate_words(text, settings.max_article_words)
    article.raw_content = truncated
    log.info("extraction_complete", word_count=len(truncated.split()))
    return article


def _fetch_html(url: str, settings: Settings) -> str:
    with httpx.Client(
        headers={"User-Agent": settings.http_user_agent},
        follow_redirects=True,
        timeout=30.0,
    ) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.text


def _truncate_words(text: str, max_words: int) -> str:
    """Truncate text to at most max_words words. Preserves whole words."""
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words])
