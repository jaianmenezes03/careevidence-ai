"""What a model call may cost and what it did cost, one entry for each attempt (ADR-011)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from enum import StrEnum

from careevidence.domain.model_calls import ModelFailure
from careevidence.domain.validation import require, require_aware, require_domain_id

# Money is a whole number of billionths of a dollar, so that sums are exact.
NANO_PER_USD = 1_000_000_000
# What a provider may add around our text: roles, separators and the schema of the answer.
OVERHEAD_TOKENS = 1_000


class Component(StrEnum):
    """Which part of the pipeline paid for the call."""

    PLANNER = "planner"
    EMBEDDING = "embedding"
    RERANKER = "reranker"
    GENERATOR = "generator"
    VERIFIER = "verifier"


def to_nano(usd: Decimal) -> int:
    """Convert dollars, rounding up, so that a cost is never recorded as less than it is."""
    require(usd.is_finite() and usd >= 0, "A cost must be a positive number or zero.")
    return int((usd * NANO_PER_USD).to_integral_value(rounding=ROUND_CEILING))


@dataclass(frozen=True, slots=True)
class Price:
    """Dollars for each million tokens, as the profile of the proxy pins them."""

    input_per_million: Decimal
    output_per_million: Decimal

    def worst_case(self, input_bytes: int, max_output_tokens: int) -> int:
        """The most that one attempt can cost. A token is never shorter than one byte."""
        require(input_bytes >= 0 and max_output_tokens > 0, "The size of a call must be known.")
        tokens = self.input_per_million * (input_bytes + OVERHEAD_TOKENS)
        return to_nano((tokens + self.output_per_million * max_output_tokens) / 1_000_000)


@dataclass(frozen=True, slots=True)
class Reservation:
    """One attempt of one call, before it leaves. A retry is another attempt."""

    budget_id: str
    call_id: str
    attempt: int
    tenant_id: str
    run_id: str
    component: Component
    route: str
    reserved_nano: int
    created_at: datetime

    def __post_init__(self) -> None:
        for value in (self.budget_id, self.call_id, self.tenant_id, self.run_id, self.route):
            require_domain_id(value)
        require(self.attempt >= 1, "The first attempt is number 1.")
        require(self.reserved_nano >= 0, "A reservation cannot be negative.")
        require_aware(self.created_at, "created_at")


@dataclass(frozen=True, slots=True)
class Charge:
    """What one attempt really used. The proxy or the provider reports it."""

    cost_nano: int
    input_tokens: int
    output_tokens: int
    latency_ms: int
    model: str
    provider: str

    def __post_init__(self) -> None:
        numbers = (self.cost_nano, self.input_tokens, self.output_tokens, self.latency_ms)
        require(min(numbers) >= 0, "A charge cannot be negative.")
        require(bool(self.model and self.provider), "A charge names its model and provider.")


@dataclass(frozen=True, slots=True)
class BudgetReport:
    """The state of one budget. An open attempt has no known cost, so its reservation counts."""

    budget_id: str
    limit_nano: int
    first_attempts: int
    first_attempts_nano: int
    retries: int
    retries_nano: int
    open_attempts: int
    open_nano: int

    @property
    def committed_nano(self) -> int:
        return self.first_attempts_nano + self.retries_nano + self.open_nano

    @property
    def left_nano(self) -> int:
        """Negative when a call cost more than its reservation."""
        return self.limit_nano - self.committed_nano


@dataclass(frozen=True, slots=True)
class AttemptOutcome:
    """How an attempt ended. Without a charge, nobody knows what it cost."""

    charge: Charge | None
    failure: ModelFailure | None

    def __post_init__(self) -> None:
        known = self.charge is not None or self.failure is not None
        require(known, "An attempt ends with a charge, a failure or both.")
