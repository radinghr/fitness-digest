"""Full pipeline orchestration.

Sequence:
  1. Build enabled sources from the source factory.
  2. Fetch articles from each source (within lookback_days).
  3. Skip articles already in the database (deduplication).
  4. Extract full text for new articles; drop on failure.
  5. Check cost cap; summarize via Anthropic; record in DB.
  6. Post each summary to Telegram (skipped in dry-run mode).

A failure at any step for one article never aborts the pipeline — other
articles and other sources continue to be processed.
"""

from __future__ import annotations

import structlog

from fitness_digest.config import Settings, load_model_pricing
from fitness_digest.cost_tracker import CostTracker
from fitness_digest.extraction import extract_article_content
from fitness_digest.models import Article, SummaryResult
from fitness_digest.persistence import ArticleRepository, create_db_engine
from fitness_digest.sources.factory import build_enabled_sources
from fitness_digest.summarizer import Summarizer
from fitness_digest.telegram import TelegramClient

logger = structlog.get_logger()


def run_pipeline(settings: Settings, *, dry_run: bool = False) -> int:
    """Execute the full digest pipeline. Returns the count of articles summarized.

    dry_run=True performs every step except posting to Telegram.
    """
    logger.info("pipeline_started", lookback_days=settings.lookback_days, dry_run=dry_run)

    pricing = load_model_pricing(settings.anthropic_model)
    cost_tracker = CostTracker(pricing=pricing, cap_usd=settings.cost_cap_usd)
    summarizer = Summarizer(settings=settings, cost_tracker=cost_tracker)

    engine = create_db_engine(settings)
    repo = ArticleRepository(engine)
    telegram = TelegramClient(settings)

    sources = build_enabled_sources(settings)
    summarized_count = 0
    cap_reached = False

    for source in sources:
        try:
            window_articles = list(source.fetch(settings.lookback_days))
        except Exception as exc:
            logger.error(
                "source_iteration_failed",
                source=source.source_name.value,
                exception_type=type(exc).__name__,
                exception_message=str(exc),
            )
            continue

        # Pre-filter against DB so we know whether any new articles exist in
        # the window before committing to extraction + summarization work.
        seen = repo.get_processed_urls(a.url for a in window_articles)
        articles_to_process = [a for a in window_articles if a.url not in seen]

        if not articles_to_process:
            # Nothing new within the lookback window — fall back to the most
            # recent articles from the source regardless of publication date.
            try:
                fallback_articles = list(source.fetch(lookback_days=None))
            except Exception as exc:
                logger.error(
                    "source_fallback_failed",
                    source=source.source_name.value,
                    exception_type=type(exc).__name__,
                    exception_message=str(exc),
                )
                continue
            seen_fb = repo.get_processed_urls(a.url for a in fallback_articles)
            articles_to_process = [a for a in fallback_articles if a.url not in seen_fb]
            if articles_to_process:
                logger.info(
                    "source_fallback_activated",
                    source=source.source_name.value,
                    window_days=settings.lookback_days,
                    fallback_count=len(articles_to_process),
                )

        for article in articles_to_process:
            if cap_reached:
                break

            result = _process_article(
                article=article,
                settings=settings,
                repo=repo,
                summarizer=summarizer,
                telegram=telegram,
                dry_run=dry_run,
            )

            if result is None and cost_tracker.would_exceed_cap(0):
                # would_exceed_cap(0) means we're already at/over the cap
                cap_reached = True
                logger.warning(
                    "pipeline_cost_cap_halting",
                    total_cost=cost_tracker.total_cost,
                    cap_usd=cost_tracker.cap_usd,
                )
                break

            if result is not None:
                summarized_count += 1

        if cap_reached:
            break

    logger.info(
        "pipeline_complete",
        summarized_count=summarized_count,
        total_cost_usd=cost_tracker.total_cost,
        total_input_tokens=cost_tracker.total_input_tokens,
        total_output_tokens=cost_tracker.total_output_tokens,
        dry_run=dry_run,
    )

    return summarized_count


def _process_article(
    *,
    article: Article,
    settings: Settings,
    repo: ArticleRepository,
    summarizer: Summarizer,
    telegram: TelegramClient,
    dry_run: bool,
) -> SummaryResult | None:
    """Process a single article end-to-end. Returns SummaryResult or None if skipped/failed."""
    if repo.is_processed(article.url):
        logger.info("article_duplicate_skipped", url=article.url)
        return None

    extracted = extract_article_content(article, settings)
    if extracted is None:
        logger.warning("article_dropped_extraction_failed", url=article.url)
        return None

    result = summarizer.summarize(extracted)
    if result is None:
        # summarizer returns None only when cost cap is reached
        return None

    repo.save(result)

    if not dry_run:
        telegram.send_summary(result)
    else:
        logger.info("dry_run_telegram_suppressed", url=article.url)

    return result
