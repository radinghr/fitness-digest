"""LLM summarization via the Anthropic API.

Token accounting is central here: every call records actual usage through the
CostTracker, and the tracker's would_exceed_cap() gate is checked before each
call so we never start a request that would push past the configured ceiling.
"""

from __future__ import annotations

import anthropic
import structlog
from anthropic.types import TextBlock

from fitness_digest.config import Settings
from fitness_digest.cost_tracker import CostTracker
from fitness_digest.enums import Prompt
from fitness_digest.models import Article, SummaryResult

logger = structlog.get_logger()


class Summarizer:
    """Wraps the Anthropic Messages API with cost tracking and cap enforcement."""

    def __init__(self, settings: Settings, cost_tracker: CostTracker) -> None:
        self._settings = settings
        self._cost_tracker = cost_tracker
        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    def summarize(self, article: Article) -> SummaryResult | None:
        """Summarize article.raw_content. Returns None if the cost cap would be exceeded.

        The pre-call estimate uses input-token count only (conservative). After the
        call, actual cost (input + output) is recorded in the tracker.
        """
        if article.raw_content is None:
            raise ValueError(f"Article has no raw_content: {article.url}")

        user_content = Prompt.USER_TEMPLATE.value.format(
            title=article.title,
            content=article.raw_content,
        )

        # Rough token estimate: 1 token ≈ 4 characters (good enough for cap pre-check)
        estimated_input_tokens = (len(Prompt.SYSTEM.value) + len(user_content)) // 4

        if self._cost_tracker.would_exceed_cap(estimated_input_tokens):
            logger.warning(
                "cost_cap_reached",
                cap_usd=self._cost_tracker.cap_usd,
                total_cost=self._cost_tracker.total_cost,
                article_url=article.url,
            )
            return None

        log = logger.bind(url=article.url, model=self._settings.anthropic_model)
        log.info("summarization_started", estimated_input_tokens=estimated_input_tokens)

        message = self._client.messages.create(
            model=self._settings.anthropic_model,
            max_tokens=256,
            system=Prompt.SYSTEM.value,
            messages=[{"role": "user", "content": user_content}],
        )

        summary_text = ""
        if message.content and isinstance(message.content[0], TextBlock):
            summary_text = message.content[0].text.strip()

        input_tokens: int = message.usage.input_tokens
        output_tokens: int = message.usage.output_tokens
        cost = self._cost_tracker.record(input_tokens, output_tokens)

        log.info(
            "summarization_complete",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            running_total_usd=self._cost_tracker.total_cost,
        )

        return SummaryResult(
            article=article,
            summary=summary_text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
        )
