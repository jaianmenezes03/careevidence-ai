"""The behavior of a Cost Ledger. The same tests run on SQLite and on real PostgreSQL."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from careevidence.application.model_spending import (
    ChargedModelCallError,
    CostLedgerPort,
    pay_for,
)
from careevidence.domain.cost_ledger import AttemptOutcome, Charge, Component, Reservation
from careevidence.domain.errors import NotFoundError, ValidationError
from careevidence.domain.model_calls import ModelCallError, ModelFailure

NOW = datetime(2026, 12, 30, 23, 0, tzinfo=UTC)
CHARGE = Charge(
    cost_nano=40,
    input_tokens=100,
    output_tokens=10,
    latency_ms=900,
    model="anthropic/claude-sonnet-5.6",
    provider="Anthropic",
)
PAID = AttemptOutcome(charge=CHARGE, failure=None)
LOST = AttemptOutcome(charge=None, failure=ModelFailure.UNAVAILABLE)


def attempt(budget_id: str, number: int = 1, **changes: Any) -> Reservation:
    reservation = Reservation(
        budget_id=budget_id,
        call_id=f"call_{uuid4().hex}",
        attempt=number,
        tenant_id="tenant_alpha",
        run_id="run_1",
        component=Component.GENERATOR,
        route="careevidence-reference",
        reserved_nano=60,
        created_at=NOW,
    )
    return replace(reservation, **changes)


class CostLedgerContract:
    """Subclasses give ``ledger`` and ``new_budget``, which adds a budget with that limit."""

    def test_the_real_cost_replaces_the_reservation(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(100)
        first = attempt(budget)
        assert ledger.reserve(first)
        assert ledger.report(budget).left_nano == 40
        assert not ledger.reserve(attempt(budget))  # 60 more do not fit
        ledger.close(first.call_id, 1, PAID)
        assert ledger.report(budget).left_nano == 60
        assert ledger.reserve(attempt(budget))  # exactly what is left

    def test_a_refused_reservation_leaves_nothing(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(59)
        assert not ledger.reserve(attempt(budget))
        assert ledger.report(budget).committed_nano == 0

    def test_each_retry_reserves_and_its_cost_is_apart(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(1_000)
        first = attempt(budget)
        for number, outcome in ((1, LOST), (2, PAID), (3, PAID)):
            assert ledger.reserve(replace(first, attempt=number))
            ledger.close(first.call_id, number, outcome)
        report = ledger.report(budget)
        assert (report.first_attempts, report.first_attempts_nano) == (0, 0)
        assert (report.retries, report.retries_nano) == (2, 80)
        assert (report.open_attempts, report.open_nano) == (1, 60)
        assert report.left_nano == 1_000 - 80 - 60

    def test_a_lost_attempt_keeps_its_reservation_until_its_cost_is_known(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(100)
        lost = attempt(budget)
        ledger.reserve(lost)
        ledger.close(lost.call_id, 1, LOST)
        assert ledger.report(budget).left_nano == 40
        ledger.close(lost.call_id, 1, AttemptOutcome(CHARGE, ModelFailure.UNAVAILABLE))
        assert ledger.report(budget).left_nano == 60

    def test_a_known_cost_never_changes(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(100)
        paid = attempt(budget)
        ledger.reserve(paid)
        ledger.close(paid.call_id, 1, PAID)
        ledger.close(paid.call_id, 1, PAID)  # a repeat
        for other in (LOST, AttemptOutcome(replace(CHARGE, cost_nano=0), None)):
            with pytest.raises(ValidationError):
                ledger.close(paid.call_id, 1, other)
        assert ledger.report(budget).first_attempts_nano == 40

    def test_one_attempt_is_reserved_only_once(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(1_000)
        same = attempt(budget)
        assert ledger.reserve(same)
        with pytest.raises(ValidationError):
            ledger.reserve(same)
        assert ledger.report(budget).open_attempts == 1

    def test_a_cost_above_the_reservation_is_recorded_and_stops_the_next_call(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(100)
        dear = attempt(budget)
        ledger.reserve(dear)
        ledger.close(dear.call_id, 1, AttemptOutcome(replace(CHARGE, cost_nano=130), None))
        assert ledger.report(budget).left_nano == -30
        assert not ledger.reserve(attempt(budget, reserved_nano=1))
        # The local model costs nothing, so an exhausted budget does not stop it.
        assert ledger.reserve(attempt(budget, reserved_nano=0))

    def test_budgets_are_apart_and_an_unknown_one_is_refused(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        one, other = new_budget(60), new_budget(60)
        assert ledger.reserve(attempt(one))
        assert ledger.reserve(attempt(other))
        with pytest.raises(NotFoundError):
            ledger.reserve(attempt("nobody"))
        with pytest.raises(NotFoundError):
            ledger.report("nobody")
        with pytest.raises(NotFoundError):
            ledger.close("nobody", 1, PAID)

    def test_parallel_attempts_never_pass_the_limit(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(60 * 5)
        with ThreadPoolExecutor(8) as pool:
            accepted = list(pool.map(ledger.reserve, [attempt(budget) for _ in range(24)]))
        assert accepted.count(True) == 5
        assert ledger.report(budget).left_nano == 0


class PayForContract:
    """The order of a paid call: reserve, call, record."""

    def test_a_call_that_does_not_fit_never_leaves(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        def call() -> tuple[str, Charge]:
            pytest.fail("the call left without a reservation")

        with pytest.raises(ModelCallError) as refused:
            pay_for(ledger, attempt(new_budget(10)), call)
        assert refused.value.failure is ModelFailure.BUDGET_EXHAUSTED
        assert not refused.value.failure.retryable

    def test_the_reservation_is_visible_while_the_call_runs(
        self, ledger: CostLedgerPort, new_budget: Callable[[int], str]
    ) -> None:
        budget = new_budget(100)

        def call() -> tuple[str, Charge]:
            assert ledger.report(budget).open_nano == 60
            return "answer", CHARGE

        assert pay_for(ledger, attempt(budget), call) == "answer"
        assert ledger.report(budget).first_attempts_nano == 40

    @pytest.mark.parametrize(
        ("error", "left"),
        [
            (ModelCallError(ModelFailure.UNAVAILABLE), 40),
            (ChargedModelCallError(ModelFailure.ROUTE_REFUSED, CHARGE), 60),
            (RuntimeError("a bug, or a dead worker"), 40),
        ],
    )
    def test_a_failure_counts_what_is_known_or_the_worst_case(
        self,
        ledger: CostLedgerPort,
        new_budget: Callable[[int], str],
        error: Exception,
        left: int,
    ) -> None:
        budget = new_budget(100)

        def call() -> tuple[str, Charge]:
            raise error

        with pytest.raises(type(error)):
            pay_for(ledger, attempt(budget), call)
        assert ledger.report(budget).left_nano == left
