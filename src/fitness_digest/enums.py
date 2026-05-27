"""String constants used in business logic. All user-facing strings, URLs, names, and
templates live here or in config so that no raw string literals appear in business logic."""

from enum import StrEnum


class SourceName(StrEnum):
    """Identifies each supported content source. Values must match TOML keys in pyproject.toml."""

    STRONGER_BY_SCIENCE = "stronger_by_science"
    BARBELL_MEDICINE = "barbell_medicine"
    RUNNERS_WORLD = "runners_world"
    PRECISION_NUTRITION = "precision_nutrition"
    HARVARD_HEALTH = "harvard_health"


class TableName(StrEnum):
    """Database table names."""

    PROCESSED_ARTICLES = "processed_articles"


class DbColumn(StrEnum):
    """Column names for the processed_articles table."""

    ID = "id"
    URL = "url"
    TITLE = "title"
    SOURCE = "source"
    PUBLISHED_AT = "published_at"
    PROCESSED_AT = "processed_at"
    SUMMARY = "summary"
    INPUT_TOKENS = "input_tokens"
    OUTPUT_TOKENS = "output_tokens"
    COST_USD = "cost_usd"


class TelegramParseMode(StrEnum):
    """Telegram message parse modes."""

    HTML = "HTML"


class TelegramTemplate(StrEnum):
    """Telegram message format templates using HTML markup."""

    ARTICLE_MESSAGE = (
        "<b>{source_name}</b>\n"
        "<b><a href='{url}'>{title}</a></b>\n\n"
        "{summary}\n\n"
        "<a href='{url}'>→ Read full article</a>"
    )


class TelegramApiPath(StrEnum):
    """Telegram Bot API URL template and method names."""

    BASE_URL = "https://api.telegram.org/bot{token}/{method}"
    SEND_MESSAGE = "sendMessage"


class Prompt(StrEnum):
    """LLM prompt content. Keeping prompts in an enum prevents scattering them through business logic."""

    SYSTEM = (
        "You are a fitness and health research assistant. "
        "Summarize the article in 2-3 sentences, focusing on key actionable insights "
        "or main findings. Be direct and specific. Do not start with 'This article' "
        "or 'The author'."
    )
    USER_TEMPLATE = "Title: {title}\n\nContent:\n{content}"


class UserFacingMessage(StrEnum):
    """All user-visible CLI output messages."""

    SOURCE_ENABLED = "{name} — enabled"
    SOURCE_DISABLED = "{name} — disabled"
    PIPELINE_COMPLETE = "Pipeline complete. Summarized {count} article(s)."
    DRY_RUN_NOTE = "Dry-run mode: Telegram messages suppressed."
    MIGRATION_COMPLETE = "Migrations applied successfully."
    NO_NEW_ARTICLES = "No new articles to process."
    COST_CAP_REACHED = "Cost cap of ${cap:.2f} reached. Stopping further LLM calls."
    ARTICLE_DROPPED = "Article dropped after {retries} failed fetch attempts: {url}"
