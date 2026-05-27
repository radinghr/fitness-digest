"""Unit tests for retry logic: success-after-failure, exhausted retries, non-retryable errors."""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import pytest

from fitness_digest.retry import call_with_retry, make_retry


def test_success_on_first_attempt() -> None:
    fn = MagicMock(return_value="ok")
    result = call_with_retry(fn, max_retries=3, base_delay=0.01)
    assert result == "ok"
    assert fn.call_count == 1


def test_success_after_one_failure() -> None:
    fn = MagicMock(side_effect=[httpx.TimeoutException("timeout"), "ok"])
    result = call_with_retry(fn, max_retries=3, base_delay=0.01)
    assert result == "ok"
    assert fn.call_count == 2


def test_retries_exhausted_raises() -> None:
    fn = MagicMock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(httpx.ConnectError):
        call_with_retry(fn, max_retries=2, base_delay=0.01)
    # max_retries=2 means 3 total attempts
    assert fn.call_count == 3


def test_non_retryable_error_not_retried() -> None:
    """ValueError is not in the retry exception set — should propagate immediately."""
    fn = MagicMock(side_effect=ValueError("bad input"))
    with pytest.raises(ValueError, match="bad input"):
        call_with_retry(fn, max_retries=3, base_delay=0.01)
    assert fn.call_count == 1


def test_http_status_error_retried() -> None:
    request = httpx.Request("GET", "https://example.com")
    response = httpx.Response(503, request=request)
    error = httpx.HTTPStatusError("503", request=request, response=response)
    fn = MagicMock(side_effect=[error, "ok"])
    result = call_with_retry(fn, max_retries=3, base_delay=0.01)
    assert result == "ok"
    assert fn.call_count == 2


def test_max_retries_zero_means_one_attempt() -> None:
    """max_retries=0 → no retries, exactly one attempt."""
    fn = MagicMock(side_effect=httpx.TimeoutException("timeout"))
    with pytest.raises(httpx.TimeoutException):
        call_with_retry(fn, max_retries=0, base_delay=0.01)
    assert fn.call_count == 1


def test_make_retry_returns_callable() -> None:
    decorator = make_retry(max_retries=1, base_delay=0.01)
    fn = MagicMock(return_value=42)
    wrapped = decorator(fn)
    result = wrapped()
    assert result == 42
