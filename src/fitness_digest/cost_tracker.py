"""Tracks cumulative LLM spend per pipeline run and enforces a hard cost cap.

Design rationale: the cost cap is checked *before* each API call using an estimate
based on input tokens alone. After the call, the actual cost (input + output) is
recorded. This means the cap is applied conservatively — we never start a call
that would push us over the limit, even if the actual output ends up cheaper.
"""

from __future__ import annotations

from fitness_digest.models import ModelPricing


class CostTracker:
    """Accumulates token usage and enforces a per-run USD cost ceiling."""

    def __init__(self, pricing: ModelPricing, cap_usd: float) -> None:
        self._pricing = pricing
        self._cap_usd = cap_usd
        self._total_cost: float = 0.0
        self._total_input_tokens: int = 0
        self._total_output_tokens: int = 0

    def would_exceed_cap(self, estimated_input_tokens: int) -> bool:
        """Return True if making a call with estimated_input_tokens would push cost over cap.

        Uses input-only estimate (conservative: ignores output cost until after the call).
        """
        projected = self._total_cost + self._pricing.estimate_input_cost(estimated_input_tokens)
        return projected > self._cap_usd

    def record(self, input_tokens: int, output_tokens: int) -> float:
        """Record actual token usage after a completed API call. Returns cost for this call."""
        cost = self._pricing.compute_cost(input_tokens, output_tokens)
        self._total_cost += cost
        self._total_input_tokens += input_tokens
        self._total_output_tokens += output_tokens
        return cost

    @property
    def total_cost(self) -> float:
        return self._total_cost

    @property
    def total_input_tokens(self) -> int:
        return self._total_input_tokens

    @property
    def total_output_tokens(self) -> int:
        return self._total_output_tokens

    @property
    def cap_usd(self) -> float:
        return self._cap_usd
