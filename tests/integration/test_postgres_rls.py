"""PostgreSQL itself denies other tenants and patients (ADR-010).

The queries here carry no filter of their own, so only row-level security can hide a row.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, Table, create_engine, func, insert, select, text, update
from sqlalchemy.exc import ProgrammingError

from careevidence.adapters.audit import SqlAuditLog, SqlAuditTrail
from careevidence.adapters.db import (
    PATIENT_TABLES,
    audit_event_table,
    case_graph_table,
    document_table,
    document_version_table,
    evidence_reference_table,
    graph_edge_table,
    projection_record_table,
    scoped_transaction,
    search_index_table,
    search_patient_chunk_table,
    search_policy_chunk_table,
)
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.graph import SqlCaseGraphWriter
from careevidence.adapters.projections.postgres import SqlProjectionStore
from careevidence.agents.graph.ports import CaseScope
from careevidence.domain.audit import (
    AuditAction,
    AuditEvent,
    AuditFilter,
    AuditOutcome,
    AuditPosition,
)
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirScope
from tests.agents.graph_store_contract import graph_of
from tests.agents.test_graph_derivation import AS_OF, view
from tests.contract.document_repository_contract import (
    NOW,
    FixedClock,
    new_scope,
    store_everything,
)
from tests.contract.projection_contract import entity
from tests.contract.search_rows import POLICY_CHUNK, index_row, patient_chunk
from tests.integration.conftest import PostgresDatabase

pytestmark = pytest.mark.integration

H0_TABLES_UNTIL_H5 = {"case"}
GRAPH_TABLES = (graph_edge_table, case_graph_table)  # derived, so the application may delete
RLS_DENIED = "row-level security"
every_table = pytest.mark.parametrize("table", PATIENT_TABLES, ids=lambda table: table.name)


@dataclass(frozen=True)
class Patients:
    mine: FhirScope
    neighbor: FhirScope  # same tenant
    stranger: FhirScope  # other tenant


@pytest.fixture(scope="module")
def patients(postgres: PostgresDatabase) -> Patients:
    """Every patient has a row in every table."""
    found = Patients(new_scope(), new_scope(), new_scope("tenant_beta"))
    repository = SqlDocumentRepository(postgres.app, FixedClock())
    # It names no patient, because each scope here is a new one.
    request = view("ServiceRequest/request.1", "Encounter/visit.1")
    with postgres.app.begin() as connection:
        connection.execute(insert(search_index_table).values(index_row("documents--b1")))
    for scope in (found.mine, found.neighbor, found.stranger):
        store_everything(repository, scope)
        graph = graph_of(request=request, scope=CaseScope(scope, "request_1", AS_OF))
        SqlCaseGraphWriter(postgres.app).replace(scope, graph)
        SqlProjectionStore(postgres.app).apply(scope, entity("shared", 1, "text"))
        with scoped_transaction(postgres.app, scope) as connection:
            row = patient_chunk("documents--b1", scope, "shared", (1.0, 0.0))
            connection.execute(insert(search_patient_chunk_table).values(row))
    return found


def _owners(connection: Connection, table: Table) -> set[tuple[str, str]]:
    query = select(table.c.tenant_id, table.c.patient_id)
    return {(row.tenant_id, row.patient_id) for row in connection.execute(query)}


def _copy_of(postgres: PostgresDatabase, table: Table, scope: FhirScope) -> dict[str, Any]:
    with postgres.admin.connect() as connection:
        query = select(table).where(table.c.patient_id == scope.patient_id)
        return dict(connection.execute(query).mappings().first() or {})


def test_every_patient_table_has_forced_security_and_one_full_policy(
    postgres: PostgresDatabase,
) -> None:
    """A new patient table without a policy fails here."""
    with postgres.admin.connect() as connection:
        with_patient = connection.execute(
            text(
                "SELECT c.relname, c.relrowsecurity AND c.relforcerowsecurity AS forced"
                " FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid"
                " WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace"
                " AND a.attname = 'patient_id' AND NOT a.attisdropped"
            )
        ).all()
        policies = connection.execute(
            text(
                "SELECT tablename, cmd, permissive, qual, with_check FROM pg_policies"
                " WHERE tablename <> 'audit_event'"  # it has no patient, and its own test below
            )
        ).all()
    names = {table.name for table in PATIENT_TABLES}
    assert {row.relname for row in with_patient} - H0_TABLES_UNTIL_H5 == names
    assert {row.relname for row in with_patient if row.forced} == names
    assert sorted(policy.tablename for policy in policies) == sorted(names)
    for policy in policies:
        assert (policy.cmd, policy.permissive) == ("ALL", "PERMISSIVE")
        assert policy.qual == policy.with_check


@every_table
@pytest.mark.parametrize("login", ["app", "owner"])
def test_unfiltered_reads_return_only_the_patient_in_scope(
    postgres: PostgresDatabase, patients: Patients, table: Table, login: str
) -> None:
    engine: Engine = getattr(postgres, login)
    with postgres.admin.connect() as connection:
        assert len(_owners(connection, table)) >= 3  # the rows exist
    for scope in (patients.mine, patients.neighbor, patients.stranger):
        with scoped_transaction(engine, scope) as connection:
            assert _owners(connection, table) == {(scope.tenant_id, scope.patient_id)}


@every_table
@pytest.mark.parametrize("login", ["app", "owner"])
def test_a_missing_empty_or_partial_scope_returns_no_row(
    postgres: PostgresDatabase, patients: Patients, table: Table, login: str
) -> None:
    mine = patients.mine
    settings = [
        {},
        {"tenant_id": "", "patient_id": ""},
        {"tenant_id": mine.tenant_id},
        {"patient_id": mine.patient_id},
        {"tenant_id": "tenant_beta", "patient_id": mine.patient_id},
        {"tenant_id": mine.tenant_id, "patient_id": "%"},
    ]
    engine: Engine = getattr(postgres, login)
    for values in settings:
        with engine.begin() as connection:
            for name, value in values.items():
                connection.execute(select(func.set_config(f"careevidence.{name}", value, True)))
            assert _owners(connection, table) == set()


@every_table
def test_the_scope_ends_with_the_transaction_on_a_reused_connection(
    postgres: PostgresDatabase, patients: Patients, table: Table
) -> None:
    engine = create_engine(postgres.app.url, pool_size=1, max_overflow=0)
    pid = select(func.pg_backend_pid())
    try:
        with scoped_transaction(engine, patients.mine) as connection:
            first = connection.execute(pid).scalar_one()
            assert _owners(connection, table)
        with engine.begin() as connection:
            assert connection.execute(pid).scalar_one() == first
            assert _owners(connection, table) == set()
        with pytest.raises(RuntimeError), scoped_transaction(engine, patients.mine):
            raise RuntimeError
        with engine.begin() as connection:
            assert _owners(connection, table) == set()
    finally:
        engine.dispose()


@every_table
@pytest.mark.parametrize("login", ["app", "owner"])
@pytest.mark.parametrize("victim", ["neighbor", "stranger"])
def test_foreign_inserts_fail(
    postgres: PostgresDatabase, patients: Patients, table: Table, login: str, victim: str
) -> None:
    foreign = _copy_of(postgres, table, getattr(patients, victim))
    with (
        pytest.raises(ProgrammingError, match=RLS_DENIED),
        scoped_transaction(getattr(postgres, login), patients.mine) as connection,
    ):
        connection.execute(insert(table).values(foreign))


@every_table
def test_unfiltered_writes_of_the_owner_touch_only_the_patient_in_scope(
    postgres: PostgresDatabase, patients: Patients, table: Table
) -> None:
    """The owner has every privilege, so here only the policy can protect the other rows."""
    mine = patients.mine
    same = update(table).values(tenant_id=table.c.tenant_id)
    with postgres.admin.connect() as connection:
        own = connection.execute(
            select(func.count()).select_from(table).where(table.c.patient_id == mine.patient_id)
        ).scalar_one()
    with scoped_transaction(postgres.owner, mine) as connection:
        assert connection.execute(same).rowcount == own
    with postgres.owner.begin() as connection:
        assert connection.execute(same).rowcount == 0
        assert connection.execute(table.delete()).rowcount == 0
    with (
        pytest.raises(ProgrammingError, match=RLS_DENIED),
        scoped_transaction(postgres.owner, mine) as connection,
    ):
        connection.execute(update(table).values(patient_id=patients.neighbor.patient_id))


def test_an_unfiltered_delete_removes_only_the_patient_in_scope(
    postgres: PostgresDatabase, patients: Patients
) -> None:
    table = evidence_reference_table
    with pytest.raises(RuntimeError), scoped_transaction(postgres.owner, patients.mine) as c:
        assert c.execute(table.delete()).rowcount == 1
        raise RuntimeError  # keep the row for the other tests


def test_an_unfiltered_delete_of_the_application_removes_only_the_graph_in_scope(
    postgres: PostgresDatabase, patients: Patients
) -> None:
    def left() -> list[int]:
        with postgres.admin.connect() as connection:
            return [len(_owners(connection, table)) for table in GRAPH_TABLES]

    before = left()
    with postgres.app.begin() as connection:
        assert [connection.execute(t.delete()).rowcount for t in GRAPH_TABLES] == [0, 0]
    with pytest.raises(RuntimeError), scoped_transaction(postgres.app, patients.mine) as c:
        assert all(c.execute(table.delete()).rowcount >= 1 for table in GRAPH_TABLES)
        raise RuntimeError  # keep the rows for the other tests
    assert left() == before


def _audit_event(run_id: str | None, tenant_id: str = "tenant_alpha") -> AuditEvent:
    return AuditEvent(
        audit_id=f"aud_{uuid.uuid4().hex}",
        tenant_id=tenant_id,
        actor_id="actor_1",
        action=AuditAction.READ_EVIDENCE,
        resource_ref="ev_1",
        outcome=AuditOutcome.ALLOWED,
        correlation_id="req_1",
        created_at=NOW,
        run_id=run_id,
    )


def test_the_application_only_appends_to_the_audit(postgres: PostgresDatabase) -> None:
    event = _audit_event("run_1")
    SqlAuditLog(postgres.app).record(event)
    with postgres.admin.connect() as connection:
        query = select(audit_event_table).where(audit_event_table.c.audit_id == event.audit_id)
        assert dict(connection.execute(query).mappings().one()) == asdict(event)
    table = audit_event_table
    for statement in (update(table).values(outcome="denied"), table.delete()):
        with (
            pytest.raises(ProgrammingError, match="permission denied"),
            postgres.app.begin() as connection,
        ):
            connection.execute(statement)
    with pytest.raises(ValidationError):  # an event is never replaced
        SqlAuditLog(postgres.app).record(event)


def test_the_application_reads_the_audit_of_one_run_at_a_time(postgres: PostgresDatabase) -> None:
    """The query has no filter, so only the policy can hide the other events."""
    mine, other = f"run_{uuid.uuid4().hex}", f"run_{uuid.uuid4().hex}"
    event = _audit_event(mine)
    for stored in (
        event,
        _audit_event(other),
        _audit_event(None),
        _audit_event(mine, "tenant_beta"),
    ):
        SqlAuditLog(postgres.app).record(stored)

    def visible(engine: Engine, tenant_id: str, run_id: str) -> set[str]:
        setting = text(
            "SELECT set_config('careevidence.tenant_id', :tenant_id, true),"
            " set_config('careevidence.run_id', :run_id, true)"
        )
        with engine.begin() as connection:
            connection.execute(setting, {"tenant_id": tenant_id, "run_id": run_id})
            return set(connection.execute(select(audit_event_table.c.audit_id)).scalars())

    for engine in (postgres.app, postgres.owner):
        assert visible(engine, "tenant_alpha", mine) == {event.audit_id}
        for scope in (("tenant_alpha", ""), ("", mine), ("tenant_alpha", "run_missing")):
            assert visible(engine, *scope) == set()
        with engine.connect() as connection:
            assert connection.execute(select(audit_event_table)).all() == []


def test_the_audit_of_a_run_is_read_in_pages(postgres: PostgresDatabase) -> None:
    """The events share one moment, so the database has to order and cut them by ID."""
    run_id = f"run_{uuid.uuid4().hex}"
    events = [_audit_event(run_id) for _ in range(5)]
    for event in events:
        SqlAuditLog(postgres.app).record(event)
    trail, found = SqlAuditTrail(postgres.app), list[AuditEvent]()
    after: AuditPosition | None = None
    while page := trail.list_run("tenant_alpha", run_id, AuditFilter(), after, 2):
        found += page
        after = AuditPosition.of(page[-1])
    assert found == sorted(events, key=lambda event: event.audit_id, reverse=True)
    denied = AuditFilter(outcome=AuditOutcome.DENIED)
    assert trail.list_run("tenant_alpha", run_id, denied, None, 2) == ()


def test_the_application_updates_only_its_columns_and_deletes_no_document(
    postgres: PostgresDatabase, patients: Patients
) -> None:
    mine = patients.mine
    allowed = [
        update(document_table).values(projection_version=document_table.c.projection_version),
        update(document_table).values(tombstoned_at=document_table.c.tombstoned_at),
        update(document_version_table).values(state=document_version_table.c.state),
        update(document_version_table).values(
            failure_reason=document_version_table.c.failure_reason
        ),
        update(search_patient_chunk_table).values(superseded_at=None),
    ]
    with scoped_transaction(postgres.app, mine) as connection:
        assert [connection.execute(statement).rowcount for statement in allowed] == [1] * 5
    derived = (*GRAPH_TABLES, projection_record_table)
    refused = [table.delete() for table in PATIENT_TABLES if table not in derived]
    refused += [update(table).values(patient_id=mine.patient_id) for table in PATIENT_TABLES]
    refused += [update(document_version_table).values(content_sha256="0" * 64)]
    refused += [text("ALTER TABLE document DISABLE ROW LEVEL SECURITY")]
    refused += [text("DROP POLICY patient_scope ON document")]
    refused += [text("SELECT * FROM outbox_event")]
    refused += [search_index_table.delete(), search_policy_chunk_table.delete()]
    refused += [update(search_index_table).values(model_id="other")]
    for statement in refused:
        with (
            pytest.raises(ProgrammingError, match=r"permission denied|must be owner"),
            scoped_transaction(postgres.app, mine) as connection,
        ):
            connection.execute(statement)


def test_a_vector_search_without_a_filter_ranks_only_the_patient_in_scope(
    postgres: PostgresDatabase,
) -> None:
    """The nearest chunk of all belongs to another patient, and only the policy hides it."""
    mine, neighbor, name = new_scope(), new_scope(), f"documents--{uuid.uuid4().hex}"
    with postgres.app.begin() as connection:
        connection.execute(insert(search_index_table).values(index_row(name)))
    for scope, chunks in (
        (mine, {"far": (0.0, 1.0), "near": (0.8, 0.6)}),
        (neighbor, {"nearest": (1.0, 0.0)}),
    ):
        with scoped_transaction(postgres.app, scope) as connection:
            rows = [patient_chunk(name, scope, key, value) for key, value in chunks.items()]
            connection.execute(insert(search_patient_chunk_table), rows)
    table = search_patient_chunk_table
    distance = table.c.embedding.op("<#>")((1.0, 0.0))  # the inner product, negative
    query = select(table.c.chunk_id, table.c.embedding).where(table.c.index_name == name)
    with scoped_transaction(postgres.app, mine) as connection:
        found = connection.execute(query.order_by(distance)).all()
    assert [row.chunk_id for row in found] == ["near", "far"]
    assert found[0].embedding == pytest.approx((0.8, 0.6))
    with postgres.app.begin() as connection:
        assert connection.execute(query.order_by(distance)).all() == []


def test_a_policy_chunk_needs_no_patient(postgres: PostgresDatabase) -> None:
    name = f"policies--{uuid.uuid4().hex}"
    with postgres.app.begin() as connection:
        connection.execute(insert(search_index_table).values(index_row(name, kind="policy")))
        row = {**POLICY_CHUNK, "index_name": name}
        connection.execute(insert(search_policy_chunk_table).values(row))
        table = search_policy_chunk_table
        query = select(table.c.embedding).where(table.c.index_name == name)
        assert connection.execute(query).scalar_one() == (1.0, 0.0)
