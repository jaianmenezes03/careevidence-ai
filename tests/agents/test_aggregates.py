"""Counts compared with answers worked out by hand, on the real tables in SQLite."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event, insert, text

from careevidence.adapters.aggregates import _METRICS, SqlAggregateReader
from careevidence.adapters.db import (
    build_engine,
    case_run_table,
    case_table,
    metadata,
    tenant_table,
)
from careevidence.agents.policy.ports import DenialReason
from careevidence.agents.tools.aggregate_tool import (
    AggregateMetric,
    AggregateScope,
    GetAggregateMetrics,
)
from careevidence.domain.errors import UpstreamUnavailableError
from tests.agents.test_tool_gateway import denied
from tests.agents.tool_support import BINDING, SUBJECT, Directory, Setup, actor

MARCH, APRIL, MAY = (datetime(2026, month, 1, tzinfo=UTC) for month in (3, 4, 5))
MINE = frozenset({"patient_1", "patient_2"})
SCOPE = AggregateScope("tenant_one", MINE)
CASES = AggregateMetric.CASES_BY_POLICY
RUNS = AggregateMetric.RUNS_BY_STATUS

# case, tenant, patient, policy, created
CASE_ROWS = [
    ("c1", "tenant_one", "patient_1", "imaging", MARCH),
    ("c2", "tenant_one", "patient_1", "device", APRIL),
    ("c3", "tenant_one", "patient_2", "imaging", MAY),
    ("c4", "tenant_one", "patient_3", "imaging", APRIL),  # not assigned
    ("c5", "tenant_two", "patient_1", "imaging", APRIL),  # same patient ID in another tenant
]
# run, case, tenant, status, created
RUN_ROWS = [
    ("r1", "c1", "tenant_one", "FAILED", MARCH),
    ("r2", "c1", "tenant_one", "QUEUED", APRIL),
    ("r3", "c3", "tenant_one", "QUEUED", MAY),
    ("r4", "c4", "tenant_one", "QUEUED", APRIL),
    ("r5", "c5", "tenant_two", "FAILED", APRIL),
    ("r6", "c2", "tenant_two", "FAILED", APRIL),  # disagrees with its case
]


def fill(engine: Engine, cases: list[Any], runs: list[Any]) -> None:
    with engine.begin() as connection:
        for case, tenant, patient, policy, created in cases:
            row = {
                "case_id": case,
                "tenant_id": tenant,
                "patient_id": patient,
                "service_request_ref": "ServiceRequest/r",
                "policy_family": policy,
                "created_at": created,
            }
            connection.execute(insert(case_table).values(row))
        for run, case, tenant, status, created in runs:
            row = {
                "run_id": run,
                "case_id": case,
                "tenant_id": tenant,
                "actor_id": "reviewer",
                "policy_id": "policy",
                "as_of": created,
                "configuration_id": "config",
                "status": status,
                "idempotency_key": run,
                "request_fingerprint": "f",
                "created_at": created,
            }
            connection.execute(insert(case_run_table).values(row))


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'cases.sqlite3'}")
    metadata.create_all(engine)
    with engine.begin() as connection:
        for tenant in ("tenant_one", "tenant_two", BINDING.tenant_id):
            row = {"tenant_id": tenant, "name": tenant, "created_at": MARCH}
            connection.execute(insert(tenant_table).values(row))
    fill(engine, CASE_ROWS, RUN_ROWS)
    yield engine
    engine.dispose()


def test_counts_match_the_answers_worked_out_by_hand(engine: Engine) -> None:
    reader = SqlAggregateReader(engine)
    assert reader.count(SCOPE, CASES, None, None) == (("device", 1), ("imaging", 2))
    assert reader.count(SCOPE, RUNS, None, None) == (("FAILED", 1), ("QUEUED", 2))


@pytest.mark.parametrize(
    ("start", "end", "cases", "runs"),
    [
        (APRIL, None, (("device", 1), ("imaging", 1)), (("QUEUED", 2),)),
        (None, APRIL, (("imaging", 1),), (("FAILED", 1),)),
        (APRIL, MAY, (("device", 1),), (("QUEUED", 1),)),
        (APRIL, APRIL, (), ()),
    ],
)
def test_interval_includes_its_start_and_not_its_end(
    engine: Engine, start: datetime | None, end: datetime | None, cases: Any, runs: Any
) -> None:
    reader = SqlAggregateReader(engine)
    assert reader.count(SCOPE, CASES, start, end) == cases
    assert reader.count(SCOPE, RUNS, start, end) == runs
    for hours in (-3, 3):  # west and east of UTC, because each one hides a different mistake
        local = timezone(timedelta(hours=hours))
        same = [None if d is None else d.astimezone(local) for d in (start, end)]
        assert reader.count(SCOPE, CASES, *same) == cases


@pytest.mark.security
@pytest.mark.parametrize("metric", AggregateMetric)
def test_other_tenants_and_patients_never_change_a_count(
    engine: Engine, metric: AggregateMetric
) -> None:
    reader = SqlAggregateReader(engine)
    before = reader.count(SCOPE, metric, None, None)
    fill(
        engine,
        [
            ("n1", "tenant_one", "patient_9", "imaging", APRIL),
            ("n2", "tenant_two", "patient_2", "device", APRIL),
        ],
        [
            ("s1", "n1", "tenant_one", "QUEUED", APRIL),
            ("s2", "n2", "tenant_two", "FAILED", APRIL),
            ("s3", "n2", "tenant_one", "FAILED", APRIL),
        ],
    )
    assert reader.count(SCOPE, metric, None, None) == before
    assert reader.count(AggregateScope("tenant_one", frozenset()), metric, None, None) == ()


@pytest.mark.security
@pytest.mark.parametrize("value", ["' OR '1'='1", "%", "x'; DROP TABLE case_run; --"])
def test_hostile_scope_counts_nothing(engine: Engine, value: str) -> None:
    reader = SqlAggregateReader(engine)
    for metric in AggregateMetric:
        assert reader.count(AggregateScope(value, MINE), metric, None, None) == ()
        assert (
            reader.count(AggregateScope("tenant_one", frozenset({value})), metric, None, None) == ()
        )
        assert reader.count(SCOPE, metric, None, None)


def test_every_metric_has_a_query_and_only_reads(engine: Engine) -> None:
    assert set(_METRICS) == set(AggregateMetric)
    statements: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *args: statements.append(args[2]))
    for metric in AggregateMetric:
        SqlAggregateReader(engine).count(SCOPE, metric, None, None)
    assert [statement.split()[0] for statement in statements] == ["SELECT"] * len(AggregateMetric)
    # SQLite happens to sort the groups by itself and PostgreSQL does not, so look at the query.
    assert all("ORDER BY" in statement for statement in statements)


def test_database_failure_carries_no_details(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE case_run"))
    with pytest.raises(UpstreamUnavailableError) as caught:
        SqlAggregateReader(engine).count(SCOPE, RUNS, None, None)
    assert "case_run" not in str(caught.value)


def test_published_definition_is_pinned() -> None:
    definition = GetAggregateMetrics.definition
    assert (definition.version, definition.sha256) == (
        "1",
        "29c3ebf13e600b3069c876b2f5696926ad5c2a114f7e3b9fa1003f4faa508993",
    )


ALL_TIME = {"created_from": None, "created_before": None}


def ask(setup: Setup, **arguments: Any) -> Any:
    return setup.gateway.call(SUBJECT, "get_aggregate_metrics", {**ALL_TIME, **arguments})


@pytest.mark.security
def test_tool_counts_only_the_patients_the_directory_assigns_now(engine: Engine) -> None:
    tenant, bound = BINDING.tenant_id, BINDING.patient_id
    fill(
        engine,
        [
            ("t1", tenant, bound, "imaging", APRIL),
            ("t2", tenant, "patient_2", "imaging", APRIL),
            ("t3", tenant, "patient_3", "imaging", APRIL),
        ],
        [],
    )
    directory = Directory(actor(assigned_patient_ids=frozenset({bound, "patient_2"})))
    setup = Setup(tools=[GetAggregateMetrics(SqlAggregateReader(engine))], directory=directory)
    first = json.loads(ask(setup, metric="cases_by_policy").content)
    assert first == {
        "metric": "cases_by_policy",
        "counted": "assigned_patients_only",
        "groups": [{"name": "imaging", "count": 2}],
    }
    directory.actor = actor()
    second = json.loads(ask(setup, metric="cases_by_policy").content)
    assert second["groups"] == [{"name": "imaging", "count": 1}]
    assert setup.audit.records[-1].record_count == 1
    directory.actor = replace(actor(), assigned_patient_ids=frozenset({"patient_2"}))
    result = denied(setup, lambda s: ask(s, metric="cases_by_policy"))
    assert result == ("not_found", DenialReason.PATIENT_SCOPE)


@pytest.mark.parametrize(
    ("metric", "start", "end", "groups"),
    [
        ("runs_by_status", None, None, {"FAILED": 1, "QUEUED": 2}),
        ("runs_by_status", "2026-04-01T00:00:00Z", None, {"QUEUED": 2}),
        ("runs_by_status", None, "2026-04-01T00:00:00Z", {"FAILED": 1}),
        ("cases_by_policy", "2026-04-01T00:00:00Z", "2026-05-01T00:00:00Z", {"device": 1}),
    ],
)
def test_tool_uses_the_metric_and_the_interval_of_the_call(
    engine: Engine, metric: str, start: str | None, end: str | None, groups: dict[str, int]
) -> None:
    tenant, bound = BINDING.tenant_id, BINDING.patient_id
    fill(
        engine,
        [("t1", tenant, bound, "imaging", MARCH), ("t2", tenant, bound, "device", APRIL)],
        [
            ("u1", "t1", tenant, "FAILED", MARCH),
            ("u2", "t1", tenant, "QUEUED", APRIL),
            ("u3", "t2", tenant, "QUEUED", MAY),
        ],
    )
    setup = Setup(tools=[GetAggregateMetrics(SqlAggregateReader(engine))])
    answer = json.loads(ask(setup, metric=metric, created_from=start, created_before=end).content)
    assert answer["metric"] == metric
    assert {group["name"]: group["count"] for group in answer["groups"]} == groups


@pytest.mark.security
@pytest.mark.parametrize(
    "arguments",
    [
        {"metric": "cases_by_patient"},
        {"metric": "SELECT * FROM case_run"},
        {},
        {"metric": "runs_by_status", "created_from": "2026-04-01T00:00:00"},
        {"metric": "runs_by_status", "created_before": "2026-04-01T00:00:00"},
        {"metric": "runs_by_status", "patient_ids": ["patient_3"]},
        {"metric": "runs_by_status", "tenant_id": "tenant_two"},
        {"metric": "runs_by_status", "group_by": "actor_id"},
    ],
)
def test_unknown_dimension_or_scope_is_refused(engine: Engine, arguments: dict[str, Any]) -> None:
    setup = Setup(tools=[GetAggregateMetrics(SqlAggregateReader(engine))])
    result = denied(setup, lambda s: ask(s, **arguments))
    assert result == ("invalid_input", DenialReason.INPUT_SCHEMA)
