"""The projection on a real MongoDB replica set. An unreachable server is a failure.

Run it with ``uv sync --group mongo``, ``uv run poe mongo-up`` and ``uv run poe test-mongo``.
One test stops the local server and starts it again. The documents are on SQLite, because the
suite of PostgreSQL already covers them.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine

from careevidence.adapters.config import ProjectionBackend, Settings
from careevidence.adapters.db import build_engine, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.projections.events import SqlProjectionEventSource
from careevidence.adapters.projections.mongo_documents import (
    ENTITIES,
    MAX_RECORD_BYTES,
    RECORDS,
)
from careevidence.api.app import create_app
from careevidence.application.projections import ProjectDocumentsUseCase, project_document
from careevidence.cli.projections import project_stored_documents
from careevidence.domain.errors import UpstreamUnavailableError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.projections import ProjectedEntity, ProjectionKind, ProjectionRecord
from tests.contract.document_repository_contract import (
    FOREIGN,
    NOW,
    FixedClock,
    foreign_scope,
    new_scope,
    seed_tenants,
)
from tests.contract.projection_contract import (
    KIND,
    ProjectionStoreContract,
    entity,
    full_document,
)
from tests.integration.processes import docker

if TYPE_CHECKING:
    from careevidence.adapters.projections.mongo import MongoProjectionStore

# The driver is optional, and the gate collects this file without it. ``poe test-mongo`` still
# fails then, because pytest exits with an error when it collects no test.
pymongo = pytest.importorskip("pymongo", reason="run uv sync --group mongo")
mongo = import_module("careevidence.adapters.projections.mongo")

pytestmark = pytest.mark.integration

# Development values from compose.yaml, valid only for the local container.
LOGIN = "careevidence_app:careevidence_app_local_dev_only"
URL = f"mongodb://{LOGIN}@127.0.0.1:27017/careevidence?directConnection=true"
COMPOSE = ("compose", "--profile", "mongo")


@pytest.fixture(scope="module")
def client() -> Iterator[Any]:
    client = mongo.open_client(URL)
    yield client
    client.close()


@pytest.fixture
def store(client: Any) -> MongoProjectionStore:
    return mongo.MongoProjectionStore(client)


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    return f"sqlite+pysqlite:///{(tmp_path / 'documents.sqlite3').as_posix()}"


@pytest.fixture
def raw(database_url: str) -> Iterator[Engine]:
    engine = build_engine(database_url)
    metadata.create_all(engine)
    seed_tenants(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def documents(raw: Engine) -> SqlDocumentRepository:
    return SqlDocumentRepository(raw, FixedClock())


@pytest.fixture
def events(raw: Engine) -> SqlProjectionEventSource:
    return SqlProjectionEventSource(raw, FixedClock())


def _settings(url: str = URL, **changes: Any) -> Settings:
    return Settings(
        _env_file=None,
        projection_backend=ProjectionBackend.MONGO,
        mongo_url=SecretStr(url),
        **changes,
    )


class TestMongo(ProjectionStoreContract):
    """The shared contract on the real server, with the login of the application."""


def test_parallel_writers_leave_the_newest_version_whole(store: MongoProjectionStore) -> None:
    for _ in range(5):
        scope = new_scope()
        versions = [entity("e", number, *[f"v{number}"] * 5) for number in range(1, 9)]
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda given, s=scope: store.apply(s, given), versions))
        assert store.get(scope, "e") == versions[-1]


def test_a_repair_beside_a_newer_write_never_mixes_their_records(
    store: MongoProjectionStore,
) -> None:
    for _ in range(20):
        scope = new_scope()
        # The damaged copy lost its records, so the two writers have no record in common.
        store.apply(scope, entity("e", 2))
        newer = entity("e", 3, *["new"] * 5)
        with ThreadPoolExecutor(2) as pool:
            repaired = pool.submit(store.repair, scope, entity("e", 2, "right"))
            applied = pool.submit(store.apply, scope, newer)
            repaired.result()
            assert applied.result()
        assert store.get(scope, "e") == newer


@pytest.mark.parametrize("kind", FOREIGN)
def test_the_same_id_in_another_scope_is_another_entity(
    store: MongoProjectionStore, kind: str
) -> None:
    scope = new_scope()
    # Not the fixed patient of the shared helper, because this server keeps its data.
    other = foreign_scope(scope, kind) if kind == "tenant" else new_scope(scope.tenant_id)
    store.apply(scope, entity("shared", 5, "mine"))
    assert store.get(other, "shared") is None
    assert store.find(other, KIND) == ()
    assert store.apply(other, entity("shared", 1, "theirs"))
    assert store.get(scope, "shared") == entity("shared", 5, "mine")
    assert [r.body["text"] for r in store.find(other, KIND)] == ["theirs"]


@pytest.mark.parametrize(
    "attack", [{"$ne": None}, {"$gt": ""}, {"$regex": ".*"}, {"$exists": True}]
)
def test_an_operator_in_place_of_a_value_finds_nothing(
    store: MongoProjectionStore, attack: dict[str, Any]
) -> None:
    scope, value = new_scope(), _untyped(attack)
    store.apply(scope, entity("e", 1, "text"))
    assert store.get(scope, value) is None
    for bypass in (
        FhirScope("actor_1", value, scope.patient_id),
        FhirScope("actor_1", scope.tenant_id, value),
        FhirScope("actor_1", value, value),
    ):
        assert store.get(bypass, "e") is None
        assert store.find(bypass, KIND) == ()


def test_an_oversized_record_is_refused_and_nothing_is_written(
    store: MongoProjectionStore,
) -> None:
    scope = new_scope()
    store.apply(scope, entity("e", 1, "kept"))
    large = ProjectionRecord(KIND, "large", {"text": "x" * MAX_RECORD_BYTES})
    small = ProjectionRecord(KIND, "small", {"text": "x"})
    with pytest.raises(ValidationError, match="too large"):
        store.apply(scope, ProjectedEntity("e", 2, (small, large)))
    assert store.get(scope, "e") == entity("e", 1, "kept")


def test_the_largest_accepted_record_fits_in_the_worst_format(store: MongoProjectionStore) -> None:
    # A list of small numbers grows the most from JSON to the format of MongoDB.
    body = {"n": [1] * (MAX_RECORD_BYTES // 3 - 10)}
    given = ProjectedEntity("e", 1, (ProjectionRecord(KIND, "r", body),))
    scope = new_scope()
    assert store.apply(scope, given)
    assert store.get(scope, "e") == given


def test_the_login_of_the_application_can_do_only_its_part(client: Any) -> None:
    data = client.get_default_database()
    forbidden = [
        lambda: data[ENTITIES].delete_one({}),
        lambda: data[RECORDS].update_one({}, {"$set": {"kind": "chunk"}}),
        lambda: data[ENTITIES].drop(),
        lambda: data[RECORDS].create_index("body"),
        lambda: data["other"].insert_one({}),
        lambda: data["other"].find_one(),
        lambda: client.admin["system.users"].find_one(),
        lambda: client.admin.command("listDatabases", authorizedDatabases=False),
    ]
    for operation in forbidden:
        with pytest.raises(pymongo.errors.OperationFailure) as refused:
            operation()
        assert refused.value.code == 13  # Unauthorized


def test_no_login_reads_nothing() -> None:
    anonymous: Any = pymongo.MongoClient(
        "mongodb://127.0.0.1:27017/?directConnection=true", serverSelectionTimeoutMS=5000
    )
    try:
        with pytest.raises(pymongo.errors.OperationFailure):
            anonymous["careevidence"][RECORDS].find_one()
    finally:
        anonymous.close()


def test_the_command_fills_mongodb_and_repeats_without_work(
    documents: SqlDocumentRepository, store: MongoProjectionStore, database_url: str
) -> None:
    scope = new_scope()
    kept, withdrawn = full_document(documents, scope), full_document(documents, scope)
    documents.tombstone(scope, withdrawn, NOW)
    settings = _settings(database_url=database_url, outbox_database_url=database_url)
    first = project_stored_documents(settings, reconcile=True)
    assert (first["backend"], first["applied"]) == ("mongo", 2)
    assert (first["repaired"], first["pending_events"]) == (0, 0)
    assert store.get(scope, kept) == project_document(documents.read_snapshot(scope, kept))
    gone = store.get(scope, withdrawn)
    assert gone is not None and gone.tombstoned and gone.records == ()
    second = project_stored_documents(settings, reconcile=True)
    assert (second["applied"], second["current"], second["repaired"]) == (0, 0, 0)


class StoppingStore:
    """Stop the server after the first write, like an outage in the middle of a run."""

    name = "mongo"

    def __init__(self, store: MongoProjectionStore) -> None:
        self._store = store
        self.stopped = False

    def get(self, scope: FhirScope, entity_id: str) -> ProjectedEntity | None:
        return self._store.get(scope, entity_id)

    def find(self, scope: FhirScope, kind: ProjectionKind) -> tuple[ProjectionRecord, ...]:
        return self._store.find(scope, kind)

    def repair(self, scope: FhirScope, given: ProjectedEntity) -> bool:
        return self._store.repair(scope, given)

    def apply(self, scope: FhirScope, given: ProjectedEntity) -> bool:
        written = self._store.apply(scope, given)
        if not self.stopped:
            docker(*COMPOSE, "stop", "--timeout", "10", "mongo")
            self.stopped = True
        return written


def test_a_server_stopped_in_the_middle_recovers_by_replay(
    documents: SqlDocumentRepository, events: SqlProjectionEventSource, store: MongoProjectionStore
) -> None:
    scope = new_scope()
    names = [full_document(documents, scope) for _ in range(3)]
    app = TestClient(create_app(_settings()))
    assert app.get("/readyz").json()["checks"]["mongo"] is True
    stopping = StoppingStore(store)
    try:
        with pytest.raises(UpstreamUnavailableError):
            ProjectDocumentsUseCase(events, documents, stopping).execute()
        assert stopping.stopped
        assert events.lag(store.name).pending_events > 0
        down = app.get("/readyz")
        assert (down.status_code, down.json()["checks"]["mongo"]) == (503, False)
        assert app.get("/healthz").status_code == 200
    finally:
        docker(*COMPOSE, "start", "mongo")
    consumer = ProjectDocumentsUseCase(events, documents, store)
    deadline = time.monotonic() + 60
    while True:
        try:
            consumer.execute()
            break
        except UpstreamUnavailableError:
            assert time.monotonic() < deadline, "MongoDB did not come back"
            time.sleep(1)
    assert events.lag(store.name).pending_events == 0
    for name in names:
        assert store.get(scope, name) == project_document(documents.read_snapshot(scope, name))
    assert app.get("/readyz").status_code == 200


@pytest.mark.parametrize(
    "url",
    [
        URL.replace(":27017", ":1"),
        URL.replace("careevidence_app_local_dev_only", "wrong"),
    ],
)
def test_a_wrong_address_or_login_is_not_ready_and_quotes_nothing(url: str) -> None:
    ready = TestClient(create_app(_settings(url))).get("/readyz")
    assert (ready.status_code, ready.json()["status"]) == (503, "degraded")
    client = mongo.open_client(url)
    with pytest.raises(UpstreamUnavailableError) as refused:
        mongo.MongoProjectionStore(client).get(new_scope(), "e")
    client.close()
    assert "careevidence_app" not in str(refused.value) and refused.value.__cause__ is None


@pytest.mark.parametrize("url", ["mongodb://app:hidden@127.0.0.1", "http://app:hidden@127.0.0.1/x"])
def test_a_url_without_a_database_is_refused_and_not_quoted(url: str) -> None:
    with pytest.raises(ValidationError) as refused:
        mongo.open_client(url)
    assert "hidden" not in str(refused.value)


def _untyped(value: Any) -> Any:
    """Pass what the types forbid, as a caller without type checks could."""
    return value
