"""Telegram Bot API delivery.

Each article summary is posted as a separate message to the configured channel.
A per-message delay is enforced to respect Telegram's rate limits.
A failed message is logged but does not prevent subsequent messages from being sent
and does not affect the database record (persistence and delivery are independent).
"""

from __future__ import annotations

import time

import httpx
import structlog

from fitness_digest.config import Settings
from fitness_digest.enums import TelegramApiPath, TelegramParseMode, TelegramTemplate
from fitness_digest.models import SummaryResult

logger = structlog.get_logger()


class TelegramClient:
    """Posts formatted article summaries to a Telegram channel."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send_summary(self, result: SummaryResult) -> bool:
        """Post a single summary message. Returns True on success, False on failure."""
        article = result.article

        # HTML special characters must be escaped in titles/source names
        source_name = _escape_html(article.source_name.value.replace("_", " ").title())
        title = _escape_html(article.title)

        text = TelegramTemplate.ARTICLE_MESSAGE.value.format(
            source_name=source_name,
            url=article.url,
            title=title,
            summary=result.summary,
        )

        url = TelegramApiPath.BASE_URL.value.format(
            token=self._settings.telegram_bot_token,
            method=TelegramApiPath.SEND_MESSAGE.value,
        )

        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.post(
                    url,
                    json={
                        "chat_id": self._settings.telegram_channel_id,
                        "text": text,
                        "parse_mode": TelegramParseMode.HTML.value,
                        "disable_web_page_preview": False,
                    },
                )
                response.raise_for_status()

            logger.info("telegram_sent", url=article.url)
            return True

        except Exception as exc:
            logger.error(
                "telegram_failed",
                url=article.url,
                exception_type=type(exc).__name__,
                exception_message=str(exc),
            )
            return False

        finally:
            # Always sleep after a send attempt (success or failure) to respect rate limits
            time.sleep(self._settings.telegram_message_delay_seconds)


def _escape_html(text: str) -> str:
    """Escape Telegram HTML special characters."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
