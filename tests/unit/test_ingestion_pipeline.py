"""Staged ingestion with the real store, repository and inspection. Only the parser is a double."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, select

from careevidence.adapters.db import build_engine, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.objects import FilesystemObjectStore
from careevidence.application.ingestion import IngestDocumentUseCase, IngestionResult
from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    DocumentState,
    DocumentVersion,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
    TableCell,
    version_as_of,
)
from careevidence.domain.errors import NotFoundError, QuarantineError, UpstreamUnavailableError
from careevidence.domain.fhir import FhirScope
from careevidence.ingestion.chunking import split_document
from careevidence.ingestion.coverage import text_coverage
from careevidence.ingestion.intake import IntakePolicy, PdfIntake
from careevidence.ingestion.text_layer import read_text_layer
from careevidence.telemetry.logging import configure_logging
from tests.contract.document_repository_contract import FixedClock, seed_tenants

H2 = Path("data/fixtures/h2")
DIGITAL = (H2 / "documents/tenant_alpha/patient_syn_01/doc_syn_001_01.v1.r1.pdf").read_bytes()
SCAN = (H2 / "documents/tenant_alpha/patient_syn_01/doc_syn_001_01.v1.r2.pdf").read_bytes()
OTHER = (H2 / "documents/tenant_alpha/patient_syn_01/doc_syn_001_02.v1.r1.pdf").read_bytes()
SCOPE = FhirScope("actor_1", "tenant_alpha", "patient_syn_01")
DAY = datetime(2026, 3, 1, tzinfo=UTC)
BOX = NormalizedBox(0.1, 0.1, 0.9, 0.2)
SOURCE = "h2_fixture"
WRITES = ("put", "add_version", "save_parsed", "save_chunks", "set_state")


def version_of(content: bytes, scope: FhirScope = SCOPE, **changes: Any) -> DocumentVersion:
    version = DocumentVersion(
        tenant_id=scope.tenant_id,
        patient_id=scope.patient_id,
        document_id="doc_1",
        version_id="v1",
        content_sha256=hashlib.sha256(content).hexdigest(),
        media_type="application/pdf",
        size_bytes=len(content),
        recorded_at=DAY,
    )
    return replace(version, **changes)


def parsed_with(*texts: str) -> ParsedDocument:
    """One page for each text. An empty text is a page where the parser found nothing."""
    return ParsedDocument(
        "fake/1",
        tuple(PageFrame(number, 420, 595) for number in range(1, len(texts) + 1)),
        tuple(
            DocumentBlock(f"b_{number}", BlockKind.PARAGRAPH, number, BOX, text)
            for number, text in enumerate(texts, start=1)
            if text
        ),
    )


class FakeParser:
    """Answers with the text of the PDF, or with a prepared document or error."""

    def __init__(self, answer: ParsedDocument | Exception | None = None) -> None:
        self.answer = answer
        self.calls = 0

    def parse(self, content: bytes, media_type: str) -> ParsedDocument:
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer or parsed_with(*read_text_layer(content))


class CrashingPort:
    """Forwards every call and stops the process, as it were, around one of them."""

    def __init__(self, port: object, method: str, after: bool) -> None:
        self._port, self._method, self._after = port, method, after

    def __getattr__(self, name: str) -> Any:
        call = getattr(self._port, name)
        if name != self._method:
            return call

        def crash(*args: Any) -> None:
            if self._after:
                call(*args)
            raise KeyboardInterrupt

        return crash


class Environment:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(exist_ok=True)
        self.engine = build_engine(f"sqlite+pysqlite:///{folder / 'db.sqlite3'}")
        metadata.create_all(self.engine)
        seed_tenants(self.engine)
        (folder / "objects").mkdir()
        self.repository = SqlDocumentRepository(self.engine, FixedClock())
        self.objects = FilesystemObjectStore(folder / "objects")
        self.parser = FakeParser()

    def use_case(
        self, crash: tuple[str, bool] | None = None, source: str = SOURCE
    ) -> IngestDocumentUseCase:
        repository: Any = self.repository
        objects: Any = self.objects
        if crash:
            repository, objects = CrashingPort(repository, *crash), CrashingPort(objects, *crash)
        intake = PdfIntake(source, IntakePolicy(frozenset({SOURCE})))
        return IngestDocumentUseCase(repository, objects, intake, self.parser, split_document)

    def ingest(self, content: bytes, scope: FhirScope = SCOPE, **changes: Any) -> IngestionResult:
        return self.use_case().execute(scope, version_of(content, scope, **changes), content)

    def stored(self) -> dict[str, list[Any]]:
        with self.engine.connect() as connection:
            rows: dict[str, list[Any]] = {
                table.name: sorted(map(tuple, connection.execute(select(table))), key=repr)
                for table in metadata.sorted_tables
            }
        keys = [self.objects.list_keys(tenant) for tenant in ("tenant_alpha", "tenant_beta")]
        return {**rows, "objects": keys}


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Environment]:
    environment = Environment(tmp_path / "main")
    yield environment
    environment.engine.dispose()


def event_types(engine: Engine) -> list[str]:
    table = metadata.tables["outbox_event"]
    query = select(table.c.event_type).order_by(table.c.projection_version)
    with engine.connect() as connection:
        return list(connection.execute(query).scalars())


def test_a_document_reaches_the_last_state_of_h2(env: Environment) -> None:
    result = env.ingest(DIGITAL)
    assert result == IngestionResult(DocumentState.UNEMBEDDED, None, 1.0, ())
    (chunk, *_) = env.repository.get_chunks(SCOPE, "doc_1", "v1")
    assert "2026-02-10" in chunk.text
    assert event_types(env.engine) == [
        "document.version_added",
        "document.parsed",
        "document.chunked",
        "document.state_changed",
    ]


def test_a_repeated_run_writes_nothing_and_does_not_parse_again(env: Environment) -> None:
    env.ingest(DIGITAL)
    before = env.stored()
    assert env.ingest(DIGITAL).state is DocumentState.UNEMBEDDED
    assert env.stored() == before
    assert env.parser.calls == 1


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("method", WRITES)
def test_a_crash_around_any_write_ends_like_an_undisturbed_run(
    env: Environment, tmp_path: Path, method: str, after: bool
) -> None:
    calm = Environment(tmp_path / "calm")
    calm.ingest(DIGITAL)
    with pytest.raises(KeyboardInterrupt):
        env.use_case((method, after)).execute(SCOPE, version_of(DIGITAL), DIGITAL)
    assert env.ingest(DIGITAL).state is DocumentState.UNEMBEDDED
    assert env.stored() == calm.stored()
    calm.engine.dispose()


def test_a_finished_step_is_not_done_again_after_a_crash(env: Environment) -> None:
    with pytest.raises(KeyboardInterrupt):
        env.use_case(("set_state", False)).execute(SCOPE, version_of(DIGITAL), DIGITAL)
    result = env.ingest(DIGITAL)
    assert result.state is DocumentState.UNEMBEDDED
    assert env.parser.calls == 1
    assert result.coverage is None  # the stored chunks were kept, so nothing was measured


def test_the_original_is_stored_before_its_event_exists(env: Environment) -> None:
    with pytest.raises(KeyboardInterrupt):
        env.use_case(("add_version", False)).execute(SCOPE, version_of(DIGITAL), DIGITAL)
    assert env.objects.list_keys("tenant_alpha") == (version_of(DIGITAL).object_key,)
    assert event_types(env.engine) == []


def test_an_outage_is_not_a_verdict_about_the_document(env: Environment) -> None:
    env.parser.answer = UpstreamUnavailableError()
    with pytest.raises(UpstreamUnavailableError):
        env.ingest(DIGITAL)
    assert env.repository.get_state(SCOPE, "doc_1", "v1") is DocumentState.INCOMPLETE
    env.parser.answer = None
    assert env.ingest(DIGITAL).state is DocumentState.UNEMBEDDED


def test_a_hostile_file_fails_before_the_parser_and_stays_failed(
    env: Environment, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    content = (H2 / "hostile/active_script.pdf").read_bytes()
    result = env.ingest(content)
    assert (result.state, result.reason) == (DocumentState.FAILED, "script")
    assert env.parser.calls == 0
    logged = capsys.readouterr().out
    assert json.loads(logged)["event"] == "document_quarantined"
    assert SCOPE.patient_id not in logged
    before = env.stored()
    assert env.ingest(content) == result
    assert env.stored() == before


def test_a_parser_that_invents_or_loses_a_page_is_refused(env: Environment) -> None:
    env.parser.answer = parsed_with("one", "two")
    result = env.ingest(DIGITAL)
    assert (result.state, result.reason) == (DocumentState.FAILED, "parser_output_invalid")
    with pytest.raises(NotFoundError):
        env.repository.get_parsed(SCOPE, "doc_1", "v1")


def test_a_file_that_is_not_accepted_leaves_no_trace(env: Environment) -> None:
    before = env.stored()
    unknown, wrong = env.use_case(source="unknown"), env.use_case()
    with pytest.raises(QuarantineError, match="unapproved_source"):
        unknown.execute(SCOPE, version_of(DIGITAL), DIGITAL)
    with pytest.raises(QuarantineError, match="content_mismatch"):
        wrong.execute(SCOPE, version_of(OTHER), DIGITAL)
    with pytest.raises(NotFoundError):
        wrong.execute(replace(SCOPE, patient_id="patient_2"), version_of(DIGITAL), DIGITAL)
    assert env.stored() == before


def test_low_coverage_stays_incomplete_without_chunks(env: Environment) -> None:
    (text,) = read_text_layer(DIGITAL)
    words = text.split()
    env.parser.answer = parsed_with(" ".join(words[: len(words) // 2]))
    result = env.ingest(DIGITAL)
    assert result.state is DocumentState.INCOMPLETE
    assert result.coverage is not None and 0.4 < result.coverage < 0.6
    assert env.repository.get_chunks(SCOPE, "doc_1", "v1") == ()
    before = env.stored()
    assert env.ingest(DIGITAL) == result
    assert env.stored() == before


def test_a_scan_without_parsed_text_stays_incomplete(env: Environment) -> None:
    env.parser.answer = parsed_with("")
    assert env.ingest(SCAN).coverage == 0
    assert env.repository.get_state(SCOPE, "doc_1", "v1") is DocumentState.INCOMPLETE


def test_a_correction_replaces_the_document_only_from_its_own_date(env: Environment) -> None:
    later = DAY + timedelta(days=1)
    env.ingest(DIGITAL)
    env.ingest(OTHER, version_id="v2", supersedes="v1", recorded_at=later)
    versions = env.repository.list_versions(SCOPE, "doc_1")
    in_force = {
        moment: version_as_of(versions, moment, tombstoned_at=None)
        for moment in (DAY - timedelta(seconds=1), DAY, later - timedelta(seconds=1), later)
    }
    assert [v and v.version_id for v in in_force.values()] == [None, "v1", "v1", "v2"]
    old = version_as_of(versions, DAY, tombstoned_at=None)
    assert old is not None
    assert env.objects.read(old) == DIGITAL
    assert "2026-02-10" in env.repository.get_chunks(SCOPE, "doc_1", "v1")[0].text


def test_a_late_record_of_an_old_version_does_not_win(env: Environment) -> None:
    second = version_of(OTHER, version_id="v2", supersedes="v1")
    first = version_of(DIGITAL, recorded_at=DAY + timedelta(days=1))
    assert version_as_of([first, second], DAY + timedelta(days=2), tombstoned_at=None) == second


def test_duplicates_are_reported_inside_one_patient_only(env: Environment) -> None:
    env.ingest(DIGITAL)
    assert env.ingest(DIGITAL, document_id="doc_2").same_content == ("doc_1",)
    for scope in (
        FhirScope("actor_1", "tenant_alpha", "patient_syn_02"),
        FhirScope("actor_1", "tenant_beta", "patient_syn_01"),
    ):
        document = f"doc_{scope.tenant_id}_{scope.patient_id}"
        result = env.ingest(DIGITAL, scope, document_id=document)
        assert result == IngestionResult(DocumentState.UNEMBEDDED, None, 1.0, ())


@pytest.mark.parametrize(
    ("declared", "found", "expected"),
    [
        (["a b c d"], ["D c B a"], 1.0),
        (["a b c d"], ["a b x y"], 0.5),
        (["a a a a"], ["a"], 0.25),  # a repeated word counts each time
        (["a b", "c d"], ["a b c d", ""], 0.5),  # words count on their own page
        (["", ""], ["scanned", ""], 0.5),
        (["a b", ""], ["a b", ""], 0.5),  # the second page may be a scan that was lost
        (["ﬁve"], ["five"], 1.0),
        ([""], [""], 0.0),
    ],
)
def test_coverage_by_hand(declared: list[str], found: list[str], expected: float) -> None:
    assert text_coverage(declared, parsed_with(*found)) == expected


def test_coverage_reads_the_cells_of_a_table() -> None:
    cell = TableCell(0, 0, "Hemoglobin 9.1", BOX)
    table = DocumentBlock("b_1", BlockKind.TABLE, 1, BOX, "table", (cell,))
    parsed = ParsedDocument("fake/1", (PageFrame(1, 420, 595),), (table,))
    assert text_coverage(["Hemoglobin 9.1"], parsed) == 1.0
