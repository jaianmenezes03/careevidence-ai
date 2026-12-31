"""The Cost Ledger on SQLite, its amounts, and the budgets that the migration approves."""

from __future__ import annotations

import runpy
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, insert

from careevidence.adapters.cost_ledger import SqlCostLedger
from careevidence.adapters.db import build_engine, cost_budget_table
from careevidence.domain.cost_ledger import (
    NANO_PER_USD,
    AttemptOutcome,
    Price,
    to_nano,
)
from careevidence.domain.errors import ValidationError
from tests.contract.cost_ledger_contract import (
    CHARGE,
    CostLedgerContract,
    PayForContract,
    attempt,
)

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def engine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    url = f"sqlite+pysqlite:///{tmp_path_factory.mktemp('ledger') / 'ledger.sqlite3'}"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
    engine = build_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture
def ledger(engine: Engine) -> SqlCostLedger:
    return SqlCostLedger(engine)


@pytest.fixture
def new_budget(engine: Engine) -> Callable[[int], str]:
    def add(limit: int) -> str:
        name = f"budget_{uuid4().hex}"
        with engine.begin() as connection:
            connection.execute(insert(cost_budget_table).values(budget_id=name, limit_nano=limit))
        return name

    return add


class TestSqlite(CostLedgerContract, PayForContract):
    pass


def test_the_migration_and_the_proxy_have_the_same_approved_budgets(
    ledger: SqlCostLedger, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_PROXY_URL", "http://unused.invalid")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "unused")
    keys = runpy.run_path(str(ROOT / "scripts/litellm/create_keys.py"))["BUDGETS"]
    for name, usd in (("h5", 15), ("h6", 25)):
        assert ledger.report(name).limit_nano == usd * NANO_PER_USD
        assert keys[f"careevidence-{name}"][1] == usd


def test_amounts_are_exact_and_round_up() -> None:
    assert to_nano(Decimal("0.0123")) == 12_300_000
    assert to_nano(Decimal("0.0000000001")) == 1
    for wrong in ("-0.1", "NaN", "Infinity"):
        with pytest.raises(ValidationError):
            to_nano(Decimal(wrong))


def test_the_worst_case_counts_every_byte_and_the_whole_answer() -> None:
    price = Price(Decimal(2), Decimal(10))
    # (4,000 bytes + 1,000 of overhead) at USD 2, and 1,000 tokens at USD 10, for each million.
    assert price.worst_case(4_000, 1_000) == to_nano(Decimal("0.02"))
    assert Price(Decimal(0), Decimal(0)).worst_case(4_000, 1_000) == 0
    with pytest.raises(ValidationError):
        price.worst_case(4_000, 0)


@pytest.mark.parametrize(
    "changes", [{"attempt": 0}, {"reserved_nano": -1}, {"run_id": "with text"}]
)
def test_an_invalid_reservation_is_refused(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        attempt("h5", **changes)


def test_an_attempt_ends_with_a_result() -> None:
    with pytest.raises(ValidationError):
        AttemptOutcome(charge=None, failure=None)
    assert AttemptOutcome(charge=CHARGE, failure=None).charge is CHARGE
