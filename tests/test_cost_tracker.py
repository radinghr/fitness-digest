"""Unit tests for CostTracker — cap not exceeded, exactly met, and exceeded."""

from __future__ import annotations

import pytest

from fitness_digest.cost_tracker import CostTracker
from fitness_digest.models import ModelPricing


@pytest.fixture()
def pricing() -> ModelPricing:
    # $1.00 per million input, $5.00 per million output
    return ModelPricing(input_per_million=1.0, output_per_million=5.0)


def test_cap_not_exceeded(pricing: ModelPricing) -> None:
    tracker = CostTracker(pricing=pricing, cap_usd=1.00)
    # 100k input tokens = $0.10 estimated cost — well under $1.00 cap
    assert not tracker.would_exceed_cap(100_000)


def test_cap_exactly_met(pricing: ModelPricing) -> None:
    tracker = CostTracker(pricing=pricing, cap_usd=1.00)
    # Record $0.90 of actual cost first
    tracker.record(input_tokens=900_000, output_tokens=0)
    # Estimating 100k more input tokens = $0.10 → total projected = $1.00 exactly
    # $1.00 is not strictly greater than $1.00 cap, so should NOT be blocked
    assert not tracker.would_exceed_cap(100_000)


def test_cap_exceeded(pricing: ModelPricing) -> None:
    tracker = CostTracker(pricing=pricing, cap_usd=1.00)
    # Record $0.95 of actual cost first
    tracker.record(input_tokens=950_000, output_tokens=0)
    # Estimating 100k more input tokens = $0.10 → projected total = $1.05 > $1.00
    assert tracker.would_exceed_cap(100_000)


def test_record_accumulates_correctly(pricing: ModelPricing) -> None:
    tracker = CostTracker(pricing=pricing, cap_usd=10.00)
    cost1 = tracker.record(input_tokens=1_000_000, output_tokens=0)
    cost2 = tracker.record(input_tokens=0, output_tokens=1_000_000)
    assert cost1 == pytest.approx(1.0)
    assert cost2 == pytest.approx(5.0)
    assert tracker.total_cost == pytest.approx(6.0)
    assert tracker.total_input_tokens == 1_000_000
    assert tracker.total_output_tokens == 1_000_000


def test_cap_with_output_tokens(pricing: ModelPricing) -> None:
    tracker = CostTracker(pricing=pricing, cap_usd=1.00)
    # Record a call with 100k input + 100k output
    # cost = (100k/1M)*1.0 + (100k/1M)*5.0 = 0.10 + 0.50 = $0.60
    tracker.record(input_tokens=100_000, output_tokens=100_000)
    assert tracker.total_cost == pytest.approx(0.60)
    # Now try 500k input estimate → $0.50 projected → total = $1.10 > $1.00
    assert tracker.would_exceed_cap(500_000)


def test_zero_retries_no_exceed(pricing: ModelPricing) -> None:
    tracker = CostTracker(pricing=pricing, cap_usd=1.00)
    assert not tracker.would_exceed_cap(0)
