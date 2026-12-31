"""The Cost Ledger on real PostgreSQL, with the login of the application."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

import pytest
from sqlalchemy import insert, update
from sqlalchemy.exc import ProgrammingError

from careevidence.adapters.cost_ledger import SqlCostLedger
from careevidence.adapters.db import cost_budget_table, cost_entry_table
from tests.contract.cost_ledger_contract import CostLedgerContract, PayForContract, attempt
from tests.integration.conftest import PostgresDatabase

pytestmark = pytest.mark.integration


@pytest.fixture
def ledger(postgres: PostgresDatabase) -> SqlCostLedger:
    return SqlCostLedger(postgres.app)


@pytest.fixture
def new_budget(postgres: PostgresDatabase) -> Callable[[int], str]:
    def add(limit: int) -> str:
        name = f"budget_{uuid4().hex}"
        with postgres.owner.begin() as connection:
            connection.execute(insert(cost_budget_table).values(budget_id=name, limit_nano=limit))
        return name

    return add


class TestPostgres(CostLedgerContract, PayForContract):
    pass


def test_the_application_cannot_raise_a_limit_or_forget_a_cost(
    postgres: PostgresDatabase, ledger: SqlCostLedger, new_budget: Callable[[int], str]
) -> None:
    budget = new_budget(100)
    assert ledger.reserve(attempt(budget))
    for statement in (
        update(cost_budget_table).values(limit_nano=10**12),
        insert(cost_budget_table).values(budget_id="mine", limit_nano=10**12),
        cost_budget_table.delete(),
        update(cost_entry_table).values(reserved_nano=0),
        update(cost_entry_table).values(budget_id=budget),
        cost_entry_table.delete(),
    ):
        with (
            pytest.raises(ProgrammingError, match="permission denied"),
            postgres.app.begin() as connection,
        ):
            connection.execute(statement)
    assert ledger.report(budget).open_nano == 60
