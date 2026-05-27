"""Database persistence via SQLAlchemy Core + psycopg3 (Neon Postgres).

Uses SQLAlchemy Core (not ORM) for simplicity. The Table object is the single
source of truth for schema — the Alembic migration is generated from it.

Deduplication key: article URL. A URL already present in processed_articles
is never re-summarized or re-sent, regardless of what run discovered it.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

import structlog
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    create_engine,
    insert,
    select,
)
from sqlalchemy.engine import Engine

from fitness_digest.config import Settings
from fitness_digest.enums import DbColumn, TableName
from fitness_digest.models import SummaryResult

logger = structlog.get_logger()

metadata = MetaData()

processed_articles = Table(
    TableName.PROCESSED_ARTICLES.value,
    metadata,
    Column(DbColumn.ID.value, Integer, primary_key=True, autoincrement=True),
    Column(DbColumn.URL.value, String, nullable=False, unique=True),
    Column(DbColumn.TITLE.value, String, nullable=False),
    Column(DbColumn.SOURCE.value, String, nullable=False),
    Column(DbColumn.PUBLISHED_AT.value, DateTime(timezone=True)),
    Column(DbColumn.PROCESSED_AT.value, DateTime(timezone=True), nullable=False),
    Column(DbColumn.SUMMARY.value, Text),
    Column(DbColumn.INPUT_TOKENS.value, Integer),
    Column(DbColumn.OUTPUT_TOKENS.value, Integer),
    Column(DbColumn.COST_USD.value, Numeric(10, 6)),
)


def create_db_engine(settings: Settings) -> Engine:
    """Create a SQLAlchemy engine connected to Neon via psycopg3."""
    return create_engine(settings.sqlalchemy_database_url(), pool_pre_ping=True)


class ArticleRepository:
    """CRUD operations for the processed_articles table."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def is_processed(self, url: str) -> bool:
        """Return True if url is already in the processed_articles table."""
        with self._engine.connect() as conn:
            stmt = select(processed_articles.c[DbColumn.ID.value]).where(
                processed_articles.c[DbColumn.URL.value] == url
            )
            result = conn.execute(stmt)
            return result.first() is not None

    def get_processed_urls(self, urls: Iterable[str]) -> frozenset[str]:
        """Return the subset of urls already in the processed_articles table.

        Single query regardless of how many URLs are passed — used by the
        pipeline to pre-filter articles before deciding whether to fall back.
        """
        url_list = list(urls)
        if not url_list:
            return frozenset()
        with self._engine.connect() as conn:
            stmt = select(processed_articles.c[DbColumn.URL.value]).where(
                processed_articles.c[DbColumn.URL.value].in_(url_list)
            )
            result = conn.execute(stmt)
            return frozenset(row[0] for row in result)

    def save(self, result: SummaryResult) -> None:
        """Insert a completed SummaryResult. Silently ignores duplicate URLs (idempotent)."""
        article = result.article
        row = {
            DbColumn.URL.value: article.url,
            DbColumn.TITLE.value: article.title,
            DbColumn.SOURCE.value: article.source_name.value,
            DbColumn.PUBLISHED_AT.value: article.published_at,
            DbColumn.PROCESSED_AT.value: datetime.now(UTC),
            DbColumn.SUMMARY.value: result.summary,
            DbColumn.INPUT_TOKENS.value: result.input_tokens,
            DbColumn.OUTPUT_TOKENS.value: result.output_tokens,
            DbColumn.COST_USD.value: result.cost_usd,
        }
        with self._engine.begin() as conn:
            try:
                conn.execute(insert(processed_articles).values(**row))
                logger.info("article_saved", url=article.url, cost_usd=result.cost_usd)
            except Exception as exc:
                # Duplicate URL on a re-run — not a fatal error
                logger.warning("article_save_skipped", url=article.url, reason=str(exc))
