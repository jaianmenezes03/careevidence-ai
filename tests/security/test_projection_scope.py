"""A projection never answers for another tenant or patient, and its consumer has no way around."""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

from careevidence.adapters.db import build_engine, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.projections.events import SqlProjectionEventSource
from careevidence.adapters.projections.memory import InMemoryProjectionStore
from careevidence.adapters.projections.postgres import SqlProjectionStore
from careevidence.domain.errors import NotFoundError
from careevidence.domain.ports import ProjectionStore
from careevidence.domain.projections import ProjectionKind
from tests.contract.document_repository_contract import (
    FOREIGN,
    SECRET_TEXT,
    FixedClock,
    foreign_scope,
    new_scope,
    seed_tenants,
)
from tests.contract.projection_contract import KIND, entity, full_document, pending_of

pytestmark = pytest.mark.security


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> ProjectionStore:
    if request.param == "memory":
        return InMemoryProjectionStore()
    engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'scope.sqlite3'}")
    metadata.create_all(engine)
    seed_tenants(engine)
    request.addfinalizer(engine.dispose)
    return SqlProjectionStore(engine)


@pytest.mark.parametrize("kind", FOREIGN)
def test_the_same_id_in_another_scope_is_another_entity(store: ProjectionStore, kind: str) -> None:
    scope = new_scope()
    other = foreign_scope(scope, kind)
    store.apply(scope, entity("shared", 5, "mine"))
    assert store.get(other, "shared") is None
    assert store.find(other, KIND) == ()
    # Not even the version is revealed: an older number is new for the other scope.
    assert store.apply(other, entity("shared", 1, "theirs"))
    assert store.get(scope, "shared") == entity("shared", 5, "mine")
    assert [r.body["text"] for r in store.find(other, KIND)] == ["theirs"]


@pytest.mark.parametrize("backend", [InMemoryProjectionStore, SqlProjectionStore])
def test_every_operation_needs_a_scope(backend: type) -> None:
    operations = [
        member
        for name, member in inspect.getmembers(backend, inspect.isfunction)
        if not name.startswith("_")
    ]
    assert {operation.__name__ for operation in operations} == {"apply", "repair", "get", "find"}
    for operation in operations:
        scope = list(inspect.signature(operation).parameters.values())[1]
        assert (scope.name, scope.default) == ("scope", inspect.Parameter.empty)


def test_a_snapshot_is_only_for_its_owner_and_events_have_no_text(tmp_path: Path) -> None:
    engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'events.sqlite3'}")
    metadata.create_all(engine)
    seed_tenants(engine)
    documents = SqlDocumentRepository(engine, FixedClock())
    scope = new_scope()
    document_id = full_document(documents, scope)
    for kind in FOREIGN:
        with pytest.raises(NotFoundError):
            documents.read_snapshot(foreign_scope(scope, kind), document_id)
    events = SqlProjectionEventSource(engine, FixedClock())
    found = pending_of(events, "memory", document_id)
    assert found and SECRET_TEXT not in json.dumps([repr(event) for event in found])
    engine.dispose()


def test_a_record_does_not_print_its_text() -> None:
    (record,) = entity("e", 1, SECRET_TEXT).records
    assert record.kind is ProjectionKind.FHIR_RESOURCE
    assert SECRET_TEXT not in repr(record)
