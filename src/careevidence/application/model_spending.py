"""Pay for a model call: reserve before it leaves, record the real cost after it (ADR-011)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from careevidence.domain.cost_ledger import AttemptOutcome, BudgetReport, Charge, Reservation
from careevidence.domain.model_calls import ModelCallError, ModelFailure


class CostLedgerPort(Protocol):
    """Every method commits before it returns."""

    def reserve(self, reservation: Reservation) -> bool:
        """Take the worst case of one attempt, or nothing when it does not fit."""
        ...

    def close(self, call_id: str, attempt: int, outcome: AttemptOutcome) -> None:
        """Record how an attempt ended. Without a charge its reservation still counts."""
        ...

    def report(self, budget_id: str) -> BudgetReport: ...


class ChargedModelCallError(ModelCallError):
    """A call that failed after it cost money, such as an answer of an unlisted provider."""

    def __init__(self, failure: ModelFailure, charge: Charge) -> None:
        super().__init__(failure)
        self.charge = charge


def pay_for[T](
    ledger: CostLedgerPort, reservation: Reservation, call: Callable[[], tuple[T, Charge]]
) -> T:
    """Run one attempt inside its budget. The call never starts without a reservation.

    An unexpected error, or a dead worker, leaves the entry open, so its worst case stays counted.
    """
    if not ledger.reserve(reservation):
        raise ModelCallError(ModelFailure.BUDGET_EXHAUSTED)
    try:
        answer, charge = call()
    except ModelCallError as error:
        spent = error.charge if isinstance(error, ChargedModelCallError) else None
        outcome = AttemptOutcome(charge=spent, failure=error.failure)
        ledger.close(reservation.call_id, reservation.attempt, outcome)
        raise
    ledger.close(reservation.call_id, reservation.attempt, AttemptOutcome(charge, None))
    return answer
