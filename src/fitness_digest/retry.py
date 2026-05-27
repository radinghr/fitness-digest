"""Retry decorator factory using tenacity with exponential backoff.

The factory pattern (make_retry) rather than module-level decorators is required
because retry parameters come from runtime Settings, not from compile-time constants.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import ParamSpec, TypeVar

import httpx
import structlog
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = structlog.get_logger()

P = ParamSpec("P")
T = TypeVar("T")


def make_retry(
    max_retries: int,
    base_delay: float,
) -> Callable[[Callable[P, T]], Callable[P, T]]:
    """Return a tenacity retry decorator for transient HTTP errors.

    Retries on httpx.HTTPError and httpx.TimeoutException using exponential backoff.
    total_attempts = max_retries + 1  (initial attempt counts as attempt #1 in tenacity).

    The return type annotation uses ParamSpec so callers keep accurate signatures.
    """
    return retry(
        stop=stop_after_attempt(max_retries + 1),
        wait=wait_exponential(multiplier=base_delay, min=base_delay, max=60.0),
        retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
        reraise=True,
        before_sleep=_log_before_sleep,
    )


def _log_before_sleep(state: RetryCallState) -> None:
    exc = state.outcome.exception() if state.outcome else None
    logger.warning(
        "http_retry",
        attempt=state.attempt_number,
        exception_type=type(exc).__name__ if exc else None,
        exception_message=str(exc) if exc else None,
    )


def call_with_retry[T](
    fn: Callable[[], T],
    max_retries: int,
    base_delay: float,
) -> T:
    """Convenience wrapper: apply make_retry to a zero-argument callable and invoke it.

    Use this instead of @make_retry when you need to retry a closure that captures
    runtime state (e.g. a URL or settings object).
    """
    wrapped: Callable[[], T] = make_retry(max_retries, base_delay)(fn)
    return wrapped()
