"""Behavior every document repository must have. Provide ``repository`` and ``raw`` fixtures."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import Engine, insert, select, update
from sqlalchemy.exc import IntegrityError

from careevidence.adapters.db import (
    document_block_table,
    document_chunk_table,
    document_table,
    document_version_table,
    evidence_reference_table,
    outbox_event_table,
    tenant_table,
)
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    DocumentState,
    DocumentSummary,
    DocumentVersion,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
    TableCell,
)
from careevidence.domain.errors import (
    CareEvidenceError,
    NotFoundError,
    QuarantineReason,
    UpstreamDataError,
    ValidationError,
)
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PageLocator, PolicyLocator
from careevidence.domain.fhir import FhirReference, FhirScope
from careevidence.ingestion.chunking import split_document

NOW = datetime(2026, 5, 2, 12, tzinfo=UTC)
SECRET_TEXT = "Hemoglobin 9.1 g/dL for the synthetic patient."
BOX = NormalizedBox(0.1, 0.2, 0.3, 1 / 3)
FOREIGN = ("tenant", "patient")


class FixedClock:
    def now_utc(self) -> datetime:
        return NOW


def new_scope(tenant_id: str = "tenant_alpha", patient_id: str | None = None) -> FhirScope:
    """Use a fresh patient, so a live server never carries state between tests."""
    return FhirScope("actor_1", tenant_id, patient_id or f"patient_{uuid.uuid4().hex}")


def make_version(scope: FhirScope, content: str = "one", **changes: Any) -> DocumentVersion:
    version = DocumentVersion(
        tenant_id=scope.tenant_id,
        patient_id=scope.patient_id,
        document_id=f"doc_{uuid.uuid4().hex}",
        version_id="v1",
        content_sha256=hashlib.sha256(content.encode()).hexdigest(),
        media_type="application/pdf",
        size_bytes=5_000_000_000,
        recorded_at=datetime(2026, 5, 1, 9, 30, 0, 123456, tzinfo=timezone(timedelta(hours=-3))),
    )
    return replace(version, **changes)


def make_parsed(body: str = SECRET_TEXT) -> ParsedDocument:
    cells = (
        TableCell(0, 0, "Test", BOX, 0.99, True),
        TableCell(1, 0, "Hemoglobin | 9.1", BOX, None),
    )
    return ParsedDocument(
        parser_version="fake/1",
        pages=(PageFrame(1, 612.0, 792.5, 90), PageFrame(2, 612, 792)),
        blocks=(
            DocumentBlock("b_z", BlockKind.HEADING, 1, BOX, "Results é"),
            DocumentBlock("b_a", BlockKind.PARAGRAPH, 1, BOX, body, confidence=0.7),
            DocumentBlock("b_m", BlockKind.TABLE, 2, BOX, "table", cells),
        ),
    )


def page_evidence(version: DocumentVersion, **changes: Any) -> EvidenceRef:
    evidence = EvidenceRef(
        tenant_id=version.tenant_id,
        patient_id=version.patient_id,
        source_id=version.document_id,
        source_version=version.version_id,
        source_sha256=version.content_sha256,
        locator=PageLocator(1, BOX, "9.1 g/dL", 11, 19, (1, 0)),
    )
    return replace(evidence, **changes)


def seed_tenants(raw: Engine) -> None:
    with raw.begin() as connection:
        for tenant_id in ("tenant_alpha", "tenant_beta"):
            row = {"tenant_id": tenant_id, "name": tenant_id, "created_at": NOW}
            connection.execute(insert(tenant_table).values(row))


def store_everything(repository: SqlDocumentRepository, scope: FhirScope) -> DocumentVersion:
    """Fill every patient table for one patient."""
    version, parsed = make_version(scope), make_parsed()
    key = (scope, version.document_id, version.version_id)
    repository.add_version(scope, version)
    repository.save_parsed(*key, parsed)
    repository.save_chunks(*key, split_document(version, parsed))
    repository.add_evidence(scope, page_evidence(version))
    return version


def events_of(raw: Engine, document_id: str) -> list[Any]:
    table = outbox_event_table
    query = select(table).where(table.c.aggregate_id == document_id)
    with raw.connect() as connection:
        return list(connection.execute(query.order_by(table.c.projection_version)).mappings())


def foreign_scope(scope: FhirScope, kind: str) -> FhirScope:
    if kind == "tenant":
        return replace(scope, tenant_id="tenant_beta")
    return replace(scope, patient_id="patient_other")


class DocumentRepositoryContract:
    @pytest.fixture
    def scope(self) -> FhirScope:
        return new_scope()

    def test_versions_roundtrip_and_a_repeat_writes_nothing(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        first = make_version(scope, effective_at=NOW)
        second = make_version(
            scope, "two", document_id=first.document_id, version_id="v2", supersedes="v1"
        )
        for version in (first, second, first, second):
            repository.add_version(scope, version)
        assert repository.get_version(scope, first.document_id, "v1") == first
        assert repository.get_version(scope, first.document_id, "v2") == second
        assert repository.get_state(scope, first.document_id, "v1") is DocumentState.INCOMPLETE
        assert [e["projection_version"] for e in events_of(raw, first.document_id)] == [1, 2]

    @pytest.mark.parametrize(
        "changes",
        [
            {"media_type": "text/plain"},
            {"version_id": "v2"},  # the same bytes are not a new version
            {"version_id": "v2", "content_sha256": "0" * 64, "supersedes": "v9"},
        ],
    )
    def test_conflicting_versions_are_refused_without_an_event(
        self,
        repository: SqlDocumentRepository,
        raw: Engine,
        scope: FhirScope,
        changes: dict[str, Any],
    ) -> None:
        version = make_version(scope)
        repository.add_version(scope, version)
        with pytest.raises(ValidationError):
            repository.add_version(scope, replace(version, **changes))
        assert repository.get_version(scope, version.document_id, "v1") == version
        assert len(events_of(raw, version.document_id)) == 1

    def test_a_version_cannot_supersede_one_of_another_document(
        self, repository: SqlDocumentRepository, scope: FhirScope
    ) -> None:
        repository.add_version(scope, make_version(scope))
        with pytest.raises(CareEvidenceError):
            repository.add_version(scope, make_version(scope, version_id="v2", supersedes="v1"))

    def test_equal_bytes_and_ids_in_other_scopes_reveal_nothing(
        self, repository: SqlDocumentRepository, scope: FhirScope
    ) -> None:
        version = make_version(scope)
        repository.add_version(scope, version)
        neighbor, stranger = new_scope(), new_scope("tenant_beta")
        repository.add_version(neighbor, make_version(neighbor))
        repository.add_version(stranger, make_version(stranger, document_id=version.document_id))
        with pytest.raises(NotFoundError):
            repository.add_version(
                neighbor, make_version(neighbor, document_id=version.document_id)
            )

    def test_versions_are_listed_in_the_order_they_were_recorded(
        self, repository: SqlDocumentRepository, scope: FhirScope
    ) -> None:
        first = make_version(scope, version_id="v9")
        document = {"document_id": first.document_id}
        second = make_version(scope, "two", version_id="v1", recorded_at=NOW, **document)
        for version in (second, first):
            repository.add_version(scope, version)
        repository.add_version(scope, make_version(scope, "three"))
        assert repository.list_versions(scope, first.document_id) == (first, second)

    def test_the_same_content_is_found_only_inside_one_patient(
        self, repository: SqlDocumentRepository, scope: FhirScope
    ) -> None:
        version, copy = make_version(scope), make_version(scope)
        for own in (version, copy, make_version(scope, "other")):
            repository.add_version(scope, own)
        for foreign in (new_scope(), new_scope("tenant_beta")):
            alone = make_version(foreign)
            repository.add_version(foreign, alone)
            assert repository.find_same_content(foreign, alone) == ()
        assert repository.find_same_content(scope, version) == (copy.document_id,)

    @pytest.mark.parametrize("kind", FOREIGN)
    def test_foreign_scopes_get_the_answer_of_a_missing_record(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope, kind: str
    ) -> None:
        version = store_everything(repository, scope)
        other, parsed = foreign_scope(scope, kind), make_parsed()
        before = len(events_of(raw, version.document_id))
        key = (other, version.document_id, "v1")
        calls: list[Callable[[], object]] = [
            lambda: repository.add_version(other, version),
            lambda: repository.get_version(*key),
            lambda: repository.list_versions(other, version.document_id),
            lambda: repository.find_same_content(other, version),
            lambda: repository.get_state(*key),
            lambda: repository.set_state(*key, DocumentState.UNEMBEDDED),
            lambda: repository.get_failure_reason(*key),
            lambda: repository.tombstone(other, version.document_id, NOW),
            lambda: repository.get_tombstone(other, version.document_id),
            lambda: repository.save_parsed(*key, parsed),
            lambda: repository.get_parsed(*key),
            lambda: repository.save_chunks(*key, split_document(version, parsed)),
            lambda: repository.get_chunks(*key),
            lambda: repository.add_evidence(other, page_evidence(version)),
            lambda: repository.get_evidence(other, page_evidence(version).evidence_id),
            lambda: repository.get_version(scope, version.document_id, "v9"),
            lambda: repository.get_evidence(scope, "ev_missing"),
        ]
        for call in calls:
            with pytest.raises(NotFoundError) as caught:
                call()
            assert caught.value.message == NotFoundError().message
        assert len(events_of(raw, version.document_id)) == before
        assert repository.list_documents(other) == ()
        assert repository.get_tombstone(scope, version.document_id) is None

    def test_scope_ids_are_validated(self, repository: SqlDocumentRepository) -> None:
        with pytest.raises(ValidationError):
            repository.get_evidence(new_scope(patient_id="a,b"), "ev_1")
        with pytest.raises(ValidationError):
            repository.get_evidence(new_scope(tenant_id=""), "ev_1")

    def test_parsed_document_and_chunks_roundtrip_and_never_change(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        version, parsed = make_version(scope), make_parsed()
        chunks = split_document(version, parsed)
        key = (scope, version.document_id, "v1")
        repository.add_version(scope, version)
        with pytest.raises(NotFoundError):
            repository.get_parsed(*key)
        with pytest.raises(ValidationError):
            repository.save_chunks(*key, chunks)  # its blocks are not stored yet
        assert repository.get_chunks(*key) == ()
        for _ in range(2):
            repository.save_parsed(*key, parsed)
            repository.save_chunks(*key, chunks)
        assert repository.get_parsed(*key) == parsed
        assert repository.get_chunks(*key) == chunks

        with pytest.raises(ValidationError):
            repository.save_parsed(*key, make_parsed("Other text."))
        with pytest.raises(ValidationError):
            repository.save_chunks(*key, (replace(chunks[0], title="Other"), *chunks[1:]))
        with pytest.raises(ValidationError):
            repository.save_chunks(*key, ())
        assert repository.get_parsed(*key) == parsed
        kinds = [event["event_type"] for event in events_of(raw, version.document_id)]
        assert kinds == ["document.version_added", "document.parsed", "document.chunked"]

    def test_state_follows_the_domain_rules(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        version = make_version(scope)
        key = (scope, version.document_id, "v1")
        repository.add_version(scope, version)
        repository.set_state(*key, DocumentState.UNEMBEDDED)
        repository.set_state(*key, DocumentState.UNEMBEDDED)
        with pytest.raises(ValidationError):
            repository.set_state(*key, DocumentState.READY)
        assert repository.get_state(*key) is DocumentState.UNEMBEDDED
        states = [json.loads(e["payload_json"])["state"] for e in events_of(raw, key[1])]
        assert states == ["INCOMPLETE", "UNEMBEDDED"]

    def test_a_failure_keeps_its_first_reason_until_it_is_tried_again(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        version = make_version(scope)
        key = (scope, version.document_id, "v1")
        repository.add_version(scope, version)
        with pytest.raises(ValidationError):
            repository.set_state(*key, DocumentState.FAILED)
        with pytest.raises(ValidationError):
            repository.set_state(*key, DocumentState.UNEMBEDDED, QuarantineReason.SCRIPT)
        assert repository.get_failure_reason(*key) is None
        for reason in (QuarantineReason.SCRIPT, QuarantineReason.MALFORMED):
            repository.set_state(*key, DocumentState.FAILED, reason)
            assert repository.get_failure_reason(*key) is QuarantineReason.SCRIPT
        assert len(events_of(raw, version.document_id)) == 2
        repository.set_state(*key, DocumentState.INCOMPLETE)
        assert repository.get_failure_reason(*key) is None

    def test_the_database_keeps_a_reason_only_for_a_failure(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        version, table = make_version(scope), document_version_table
        repository.add_version(scope, version)
        query = update(table).where(table.c.document_id == version.document_id)
        with pytest.raises(IntegrityError), raw.begin() as connection:
            connection.execute(query.values(failure_reason="script"))

    def test_a_tombstone_is_final_and_keeps_the_content(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        version = store_everything(repository, scope)
        document_id, at = version.document_id, NOW - timedelta(hours=1)
        assert repository.get_tombstone(scope, document_id) is None
        for moment in (at, NOW):
            repository.tombstone(scope, document_id, moment)
        assert repository.get_tombstone(scope, document_id) == at
        *_, event = events_of(raw, document_id)
        assert (event["event_type"], event["projection_version"]) == ("document.tombstoned", 4)

        repository.add_version(scope, version)  # a repeat of what is stored is still harmless
        with pytest.raises(ValidationError):
            repository.add_version(
                scope, make_version(scope, "two", document_id=document_id, version_id="v2")
            )
        assert len(events_of(raw, document_id)) == 4
        assert repository.list_versions(scope, document_id) == (version,)
        assert repository.get_chunks(scope, document_id, "v1")
        evidence = page_evidence(version)
        assert repository.get_evidence(scope, evidence.evidence_id) == evidence

    def test_the_event_of_a_tombstone_names_the_version_in_force(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        """``v1`` is recorded last, but ``v3`` replaced it."""
        late = make_version(scope, recorded_at=NOW - timedelta(hours=2))
        document_id = late.document_id
        repository.add_version(scope, late)
        newer = make_version(
            scope, "three", document_id=document_id, version_id="v3", supersedes="v1"
        )
        repository.add_version(scope, newer)
        repository.tombstone(scope, document_id, NOW)
        *_, event = events_of(raw, document_id)
        assert json.loads(event["payload_json"])["version_id"] == "v3"

    def test_a_tombstone_needs_a_date_that_can_be_true(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        version = make_version(scope)
        repository.add_version(scope, version)
        too_early = version.recorded_at - timedelta(microseconds=1)
        for moment in (too_early, NOW + timedelta(microseconds=1), NOW.replace(tzinfo=None)):
            with pytest.raises(ValidationError):
                repository.tombstone(scope, version.document_id, moment)
        assert len(events_of(raw, version.document_id)) == 1
        repository.tombstone(scope, version.document_id, version.recorded_at)

    def test_documents_are_listed_with_their_newest_date_and_tombstone(
        self, repository: SqlDocumentRepository, scope: FhirScope
    ) -> None:
        suffix = uuid.uuid4().hex
        kept, gone = f"doc_a_{suffix}", f"doc_b_{suffix}"
        first = make_version(scope, document_id=kept)
        second = make_version(
            scope, "two", document_id=kept, version_id="v2", recorded_at=NOW, supersedes="v1"
        )
        other = make_version(scope, document_id=gone)
        for version in (other, first, second):
            repository.add_version(scope, version)
        repository.tombstone(scope, gone, NOW)
        assert repository.list_documents(scope) == (
            DocumentSummary(kept, NOW, None),
            DocumentSummary(gone, other.recorded_at, NOW),
        )

    def test_events_are_ordered_and_carry_no_text(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        version = store_everything(repository, scope)
        events = events_of(raw, version.document_id)
        assert [event["projection_version"] for event in events] == [1, 2, 3]
        assert len({event["event_id"] for event in events}) == 3
        for event in events:
            assert (event["tenant_id"], event["schema_version"]) == ("tenant_alpha", 1)
            assert event["published_at"] is None
            assert json.loads(event["payload_json"]) == {
                "patient_id": scope.patient_id,
                "document_id": version.document_id,
                "version_id": "v1",
                "content_sha256": version.content_sha256,
                "state": "INCOMPLETE",
            }

    def test_a_failed_event_rolls_the_change_back(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        """Take the number of the next event, so only the outbox insert can fail."""

        def block_event(document_id: str, number: int) -> None:
            row = {
                "event_id": f"evt_{uuid.uuid4().hex}",
                "tenant_id": scope.tenant_id,
                "aggregate_id": document_id,
                "event_type": "test.blocker",
                "payload_json": "{}",
                "projection_version": number,
                "created_at": NOW,
            }
            with raw.begin() as connection:
                connection.execute(insert(outbox_event_table).values(row))

        version = make_version(scope)
        block_event(version.document_id, 1)
        with pytest.raises(CareEvidenceError):
            repository.add_version(scope, version)
        for table in (document_table, document_version_table):
            query = select(table).where(table.c.document_id == version.document_id)
            with raw.connect() as connection:
                assert connection.execute(query).all() == []

        stored = make_version(scope)
        key = (scope, stored.document_id, "v1")
        repository.add_version(scope, stored)
        block_event(stored.document_id, 2)
        with pytest.raises(CareEvidenceError):
            repository.set_state(*key, DocumentState.UNEMBEDDED)
        with pytest.raises(CareEvidenceError):
            repository.save_parsed(*key, make_parsed())
        assert repository.get_state(*key) is DocumentState.INCOMPLETE
        with pytest.raises(NotFoundError):
            repository.get_parsed(*key)

    def test_every_kind_of_evidence_roundtrips(
        self, repository: SqlDocumentRepository, scope: FhirScope
    ) -> None:
        version = make_version(scope)
        repository.add_version(scope, version)
        reference = FhirReference.parse("Observation/obs.1/_history/2")
        policy = PolicyLocator("policy_1", "r2", "Section é", NOW)
        cited = [
            page_evidence(version),
            page_evidence(version, locator=PageLocator(2, BOX, "9.1", 0, 3)),
            page_evidence(version, source_id="obs_1", locator=FhirLocator(reference, "/value")),
            page_evidence(version, source_id="policy_1", source_version="r2", locator=policy),
        ]
        for evidence in cited * 2:
            repository.add_evidence(scope, evidence)
        assert [repository.get_evidence(scope, e.evidence_id) for e in cited] == cited

    @pytest.mark.parametrize("changes", [{"source_version": "v9"}, {"source_sha256": "0" * 64}])
    def test_page_evidence_must_match_a_stored_version(
        self, repository: SqlDocumentRepository, scope: FhirScope, changes: dict[str, Any]
    ) -> None:
        version = make_version(scope)
        repository.add_version(scope, version)
        with pytest.raises(ValidationError):
            repository.add_evidence(scope, page_evidence(version, **changes))

    def test_altered_evidence_is_never_returned(
        self, repository: SqlDocumentRepository, raw: Engine, scope: FhirScope
    ) -> None:
        version = make_version(scope)
        evidence, table = page_evidence(version), evidence_reference_table
        repository.add_version(scope, version)
        repository.add_evidence(scope, evidence)
        altered = {"locator_json": '[2,[0.1,0.2,0.3,0.4],"9.1",0,3,null]'}
        with raw.begin() as connection:
            query = update(table).where(table.c.evidence_id == evidence.evidence_id)
            connection.execute(query.values(altered))
        with pytest.raises(UpstreamDataError):
            repository.get_evidence(scope, evidence.evidence_id)

    @pytest.mark.parametrize("broken", ["nul \x00 byte", "lone \ud800 surrogate"])
    def test_text_the_database_cannot_hold_is_refused(
        self, repository: SqlDocumentRepository, scope: FhirScope, broken: str
    ) -> None:
        version = make_version(scope)
        repository.add_version(scope, version)
        with pytest.raises(ValidationError):
            repository.save_parsed(scope, version.document_id, "v1", make_parsed(broken))

    @pytest.mark.parametrize("kind", FOREIGN)
    @pytest.mark.parametrize(
        "table",
        [
            document_version_table,
            document_block_table,
            document_chunk_table,
            evidence_reference_table,
        ],
        ids=lambda table: table.name,
    )
    def test_the_database_refuses_references_across_scopes(
        self,
        repository: SqlDocumentRepository,
        raw: Engine,
        scope: FhirScope,
        table: Any,
        kind: str,
    ) -> None:
        """``raw`` skips the adapter and, on PostgreSQL, row-level security too."""
        version = store_everything(repository, scope)
        other = foreign_scope(scope, kind)
        key = {
            document_version_table: "version_id",
            document_block_table: "block_id",
            document_chunk_table: "chunk_id",
            evidence_reference_table: "evidence_id",
        }[table]
        with raw.connect() as connection:
            query = select(table).where(table.c.document_id == version.document_id)
            row = dict(connection.execute(query).mappings().first() or {})
        moved = {"tenant_id": other.tenant_id, "patient_id": other.patient_id}
        if "position" in row:
            moved["position"] = 99
        if table is document_version_table:
            moved["content_sha256"] = "0" * 64
        with raw.begin() as connection:
            connection.execute(
                insert(table).values({**row, **_same_scope(moved), key: f"copy_{uuid.uuid4().hex}"})
            )
        with pytest.raises(IntegrityError, match=r"(?i)foreign key"), raw.begin() as connection:
            connection.execute(
                insert(table).values({**row, **moved, key: f"copy_{uuid.uuid4().hex}"})
            )


def _same_scope(moved: dict[str, Any]) -> dict[str, Any]:
    """Control row: the same insert works when it stays in its own scope."""
    row = {k: v for k, v in moved.items() if k not in ("tenant_id", "patient_id")}
    if "position" in row:
        row["position"] = 98
    if "content_sha256" in row:
        row["content_sha256"] = "1" * 64
    return row
