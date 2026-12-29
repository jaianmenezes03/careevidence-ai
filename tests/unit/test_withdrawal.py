"""Withdrawal of documents that left the source, with the real repository on SQLite."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from careevidence.adapters.db import build_engine, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.application.withdrawal import (
    SourceListing,
    WithdrawalResult,
    WithdrawMissingDocumentsUseCase,
)
from careevidence.domain.documents import version_as_of
from careevidence.domain.errors import DeletionFuseError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.telemetry.logging import configure_logging
from tests.contract.document_repository_contract import (
    NOW,
    FixedClock,
    events_of,
    make_version,
    seed_tenants,
)

pytestmark = pytest.mark.unit

SCOPE = FhirScope("actor_1", "tenant_alpha", "patient_syn_01")
FOUR = ("doc_a", "doc_b", "doc_c", "doc_d")


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'db.sqlite3'}")
    metadata.create_all(engine)
    seed_tenants(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def repository(engine: Engine) -> SqlDocumentRepository:
    return SqlDocumentRepository(engine, FixedClock())


def store(repository: SqlDocumentRepository, *ids: str, scope: FhirScope = SCOPE) -> None:
    for document_id in ids:
        repository.add_version(scope, make_version(scope, document_id=document_id))


def withdraw(repository: Any, *listed: str, read_at: datetime = NOW) -> WithdrawalResult:
    listing = SourceListing(frozenset(listed), read_at)
    return WithdrawMissingDocumentsUseCase(repository).execute(SCOPE, listing)


def withdrawn(repository: SqlDocumentRepository) -> list[str]:
    documents = repository.list_documents(SCOPE)
    return [d.document_id for d in documents if d.tombstoned_at is not None]


def test_a_missing_document_ends_at_the_reading_and_stays_readable_before_it(
    engine: Engine, repository: SqlDocumentRepository
) -> None:
    store(repository, *FOUR)
    for expected in (("doc_b",), ()):  # the second run finds nothing to do
        assert withdraw(repository, "doc_a", "doc_c", "doc_d") == WithdrawalResult(expected, ())
    assert withdrawn(repository) == ["doc_b"]
    assert len(events_of(engine, "doc_b")) == 2

    versions = repository.list_versions(SCOPE, "doc_b")
    ended = repository.get_tombstone(SCOPE, "doc_b")
    before = NOW - timedelta(microseconds=1)
    assert version_as_of(versions, before, tombstoned_at=ended) == versions[0]
    assert version_as_of(versions, NOW, tombstoned_at=ended) is None


@pytest.mark.parametrize(
    "listed",
    [
        (),
        ("doc_a",),
        ("doc_a", "doc_w", "doc_x", "doc_y", "doc_z"),  # as long as before, but with other IDs
    ],
    ids=["empty", "smaller", "unknown"],
)
def test_the_fuse_stops_before_the_first_tombstone(
    repository: SqlDocumentRepository, listed: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    store(repository, *FOUR)
    with pytest.raises(DeletionFuseError):
        withdraw(repository, *listed)
    assert withdrawn(repository) == []
    logged = capsys.readouterr().out
    assert json.loads(logged)["event"] == "deletion_fuse_blown"
    assert SCOPE.patient_id not in logged


def test_the_fuse_allows_exactly_half(repository: SqlDocumentRepository) -> None:
    store(repository, *FOUR)
    assert withdraw(repository, "doc_a", "doc_b").withdrawn == ("doc_c", "doc_d")


def test_the_only_document_is_never_withdrawn_by_an_empty_listing(
    repository: SqlDocumentRepository,
) -> None:
    assert withdraw(repository) == WithdrawalResult((), ())  # nothing stored, nothing to lose
    store(repository, "doc_a")
    with pytest.raises(DeletionFuseError):
        withdraw(repository)


def test_an_old_listing_says_nothing_about_newer_documents(
    repository: SqlDocumentRepository,
) -> None:
    """They do not count for the fuse either: here one of two is missing, not one of four."""
    old = make_version(SCOPE).recorded_at
    store(repository, "doc_a", "doc_b")
    for document_id in ("doc_new_1", "doc_new_2"):
        version = make_version(SCOPE, document_id=document_id, recorded_at=NOW)
        repository.add_version(SCOPE, version)
    assert withdraw(repository, "doc_a", read_at=old).withdrawn == ("doc_b",)
    with pytest.raises(DeletionFuseError):
        withdraw(repository, read_at=old)


def test_a_document_that_returns_is_reported_and_stays_withdrawn(
    repository: SqlDocumentRepository,
) -> None:
    store(repository, *FOUR)
    withdraw(repository, "doc_a", "doc_c", "doc_d", read_at=NOW - timedelta(hours=1))
    earlier = NOW - timedelta(hours=2)
    assert withdraw(repository, *FOUR, read_at=earlier).returned == ()  # read before it left
    assert withdraw(repository, *FOUR) == WithdrawalResult((), ("doc_b",))
    assert withdrawn(repository) == ["doc_b"]


def test_a_run_that_stopped_half_way_is_finished_by_the_next_one(
    engine: Engine, repository: SqlDocumentRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    store(repository, *FOUR)
    tombstone = repository.tombstone

    def crash_on_the_second(scope: FhirScope, document_id: str, at: datetime) -> None:
        if document_id == "doc_d":
            raise KeyboardInterrupt
        tombstone(scope, document_id, at)

    with monkeypatch.context() as patched:
        patched.setattr(repository, "tombstone", crash_on_the_second)
        with pytest.raises(KeyboardInterrupt):
            withdraw(repository, "doc_a", "doc_b")
    assert withdrawn(repository) == ["doc_c"]
    assert withdraw(repository, "doc_a", "doc_b").withdrawn == ("doc_d",)
    assert [len(events_of(engine, document_id)) for document_id in FOUR] == [1, 1, 2, 2]


def test_other_patients_and_tenants_are_not_touched(repository: SqlDocumentRepository) -> None:
    others = (
        FhirScope("actor_1", "tenant_alpha", "patient_syn_02"),
        FhirScope("actor_1", "tenant_beta", "patient_syn_01"),
    )
    store(repository, "doc_a", "doc_b")
    for number, scope in enumerate(others):
        store(repository, f"doc_other_{number}", scope=scope)
    assert withdraw(repository, "doc_a").withdrawn == ("doc_b",)
    for scope in others:
        assert [d.tombstoned_at for d in repository.list_documents(scope)] == [None]


def test_a_listing_is_validated() -> None:
    with pytest.raises(ValidationError):
        SourceListing(frozenset({"doc a"}), NOW)
    with pytest.raises(ValidationError):
        SourceListing(frozenset({"doc_a"}), NOW.replace(tzinfo=None))
