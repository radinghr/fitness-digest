"""CLI entry point. Running `fitness-digest` with no subcommand executes the full pipeline."""

from __future__ import annotations

import sys

import click
import structlog

from fitness_digest.config import Settings
from fitness_digest.enums import UserFacingMessage
from fitness_digest.sources.factory import list_sources

logger = structlog.get_logger()


def _configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(20),  # INFO level
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
    )


@click.group(invoke_without_command=True)
@click.pass_context
def cli(ctx: click.Context) -> None:
    """fitness-digest: fetch, summarize, and deliver fitness articles to Telegram."""
    _configure_logging()
    if ctx.invoked_subcommand is None:
        ctx.invoke(run)


@cli.command()
def run() -> None:
    """Fetch articles, summarize, and post to Telegram (full pipeline)."""
    from fitness_digest.pipeline import run_pipeline

    settings = _load_settings()
    count = run_pipeline(settings, dry_run=False)
    click.echo(UserFacingMessage.PIPELINE_COMPLETE.value.format(count=count))


@cli.command(name="dry-run")
def dry_run() -> None:
    """Fetch, extract, and summarize articles but suppress Telegram delivery."""
    from fitness_digest.pipeline import run_pipeline

    settings = _load_settings()
    click.echo(UserFacingMessage.DRY_RUN_NOTE.value)
    count = run_pipeline(settings, dry_run=True)
    click.echo(UserFacingMessage.PIPELINE_COMPLETE.value.format(count=count))


@cli.command(name="list-sources")
def list_sources_cmd() -> None:
    """Show all configured sources and their enabled/disabled status."""
    settings = _load_settings()
    for display_name, enabled in list_sources(settings):
        if enabled:
            click.echo(UserFacingMessage.SOURCE_ENABLED.value.format(name=display_name))
        else:
            click.echo(UserFacingMessage.SOURCE_DISABLED.value.format(name=display_name))


@cli.command()
def migrate() -> None:
    """Apply database migrations (idempotent — safe to run multiple times)."""
    import os
    from pathlib import Path

    from alembic import command as alembic_command
    from alembic.config import Config as AlembicConfig

    settings = _load_settings()
    os.environ["DATABASE_URL"] = settings.database_url

    # Locate alembic.ini relative to project root (same strategy as config.py)
    alembic_ini = Path.cwd() / "alembic.ini"
    if not alembic_ini.exists():
        alembic_ini = Path(__file__).parent.parent.parent / "alembic.ini"

    alembic_cfg = AlembicConfig(str(alembic_ini))
    alembic_command.upgrade(alembic_cfg, "head")
    click.echo(UserFacingMessage.MIGRATION_COMPLETE.value)


def _load_settings() -> Settings:
    """Load and validate settings; print a clear error and exit on failure."""
    try:
        return Settings()  # type: ignore[call-arg]  # pydantic-settings reads required fields from env vars at runtime
    except Exception as exc:
        click.echo(f"Configuration error: {exc}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    cli()
