"""The Cost Ledger in SQL. One budget is reserved by one transaction at a time."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime

from sqlalchemy import Connection, Engine, and_, case, func, insert, select, update

from careevidence.adapters.db import cost_budget_table, cost_entry_table
from careevidence.adapters.db_errors import StoredConflictError, database_errors
from careevidence.domain.cost_ledger import AttemptOutcome, BudgetReport, Reservation
from careevidence.domain.errors import NotFoundError


def _now() -> datetime:
    return datetime.now(UTC)


class SqlCostLedger:
    """Implements ``CostLedgerPort``."""

    def __init__(self, engine: Engine, now: Callable[[], datetime] = _now) -> None:
        self._engine = engine
        self._now = now

    def reserve(self, reservation: Reservation) -> bool:
        with database_errors(), self._engine.begin() as connection:
            # The update locks the budget until the end, so parallel attempts cannot all fit.
            budget = cost_budget_table
            locked = connection.execute(
                update(budget)
                .where(budget.c.budget_id == reservation.budget_id)
                .values(last_reserved_at=self._now())
            )
            if locked.rowcount != 1:
                raise NotFoundError("Unknown budget.")
            report = _report(connection, reservation.budget_id)
            # A call without cost also passes when the budget is exhausted.
            if reservation.reserved_nano > max(report.left_nano, 0):
                return False
            row = {**asdict(reservation), "component": reservation.component.value}
            connection.execute(insert(cost_entry_table).values(row))
            return True

    def close(self, call_id: str, attempt: int, outcome: AttemptOutcome) -> None:
        entry = cost_entry_table
        this = and_(entry.c.call_id == call_id, entry.c.attempt == attempt)
        charge = None if outcome.charge is None else asdict(outcome.charge)
        values = {
            **(charge or {}),
            "failure": None if outcome.failure is None else outcome.failure.value,
        }
        with database_errors(), self._engine.begin() as connection:
            changed = connection.execute(
                update(entry)
                .where(this, entry.c.cost_nano.is_(None))
                .values(**values, closed_at=self._now())
            )
            if changed.rowcount == 1:
                return
            stored = connection.execute(select(entry).where(this)).mappings().one_or_none()
            if stored is None:
                raise NotFoundError("Unknown attempt.")
            # Closing again with the same result is a repeat. A known cost never changes.
            if any(stored[name] != value for name, value in values.items()):
                raise StoredConflictError

    def report(self, budget_id: str) -> BudgetReport:
        with database_errors(), self._engine.connect() as connection:
            return _report(connection, budget_id)


def _report(connection: Connection, budget_id: str) -> BudgetReport:
    budget, entry = cost_budget_table, cost_entry_table
    found = connection.execute(
        select(budget.c.limit_nano).where(budget.c.budget_id == budget_id)
    ).one_or_none()
    if found is None:
        raise NotFoundError("Unknown budget.")
    known = entry.c.cost_nano.is_not(None)
    groups = {
        "first_attempts": (and_(known, entry.c.attempt == 1), entry.c.cost_nano),
        "retries": (and_(known, entry.c.attempt > 1), entry.c.cost_nano),
        "open": (~known, entry.c.reserved_nano),
    }
    columns = []
    for name, (condition, amount) in groups.items():
        columns.append(func.count(case((condition, 1))).label(name))
        columns.append(func.coalesce(func.sum(case((condition, amount))), 0).label(f"{name}_nano"))
    row = connection.execute(select(*columns).where(entry.c.budget_id == budget_id)).one()
    return BudgetReport(
        budget_id=budget_id,
        limit_nano=found.limit_nano,
        first_attempts=row.first_attempts,
        first_attempts_nano=int(row.first_attempts_nano),
        retries=row.retries,
        retries_nano=int(row.retries_nano),
        open_attempts=row.open,
        open_nano=int(row.open_nano),
    )
