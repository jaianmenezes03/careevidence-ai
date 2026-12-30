"""Ingestion of a whole source listing, its fixture reader and the command around them."""

from __future__ import annotations

import copy
import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.parsing import docling
from careevidence.application.source_ingestion import IngestSourceUseCase, SourceIngestionResult
from careevidence.application.withdrawal import WithdrawMissingDocumentsUseCase
from careevidence.cli import documents as command
from careevidence.cli.main import app
from careevidence.domain.documents import DocumentState, DocumentVersion
from careevidence.domain.errors import (
    DeletionFuseError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.domain.fhir import RECORDED_AT_URL, FhirScope
from careevidence.ingestion.corpus import CorpusBundle, laboratory_panels, load_corpus
from careevidence.ingestion.fixture_documents import read_patient_documents
from tests.unit.test_ingestion_pipeline import DAY, H2, Environment, parsed_with, version_of

pytestmark = pytest.mark.unit

DOCUMENTS = H2 / "documents"
BUNDLES = {b.patient_id: b for b in load_corpus(Path("data/fixtures/h1/fhir")).bundles}
PATIENT = "patient_syn_04"  # has a corrected document
SCOPE = FhirScope("actor_1", "tenant_alpha", PATIENT)
READ_AT = datetime(2026, 8, 1, tzinfo=UTC)  # after the last document of the corpus
type Listing = tuple[tuple[DocumentVersion, bytes], ...]


class LaterClock:
    def now_utc(self) -> datetime:
        return READ_AT + timedelta(days=1)


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Environment]:
    environment = Environment(tmp_path / "main")
    environment.repository = SqlDocumentRepository(environment.engine, LaterClock())
    yield environment
    environment.engine.dispose()


@pytest.fixture(scope="module")
def listing() -> Listing:
    return read_patient_documents(DOCUMENTS, BUNDLES[PATIENT])


def source_use_case(env: Environment) -> IngestSourceUseCase:
    return IngestSourceUseCase(env.use_case(), WithdrawMissingDocumentsUseCase(env.repository))


def ingest(
    env: Environment, listing: Listing, read_at: datetime = READ_AT
) -> SourceIngestionResult:
    return source_use_case(env).execute(SCOPE, listing, read_at)


def test_every_original_is_read_once_and_no_scan_is() -> None:
    read = [
        f"{v.tenant_id}/{v.patient_id}/{v.document_id}.{v.version_id}.r1.pdf"
        for bundle in BUNDLES.values()
        if bundle.patient_id is not None
        for v, _ in read_patient_documents(DOCUMENTS, bundle)
    ]
    on_disk = [p.relative_to(DOCUMENTS).as_posix() for p in DOCUMENTS.rglob("*.r1.pdf")]
    assert sorted(read) == sorted(on_disk)


def test_a_correction_supersedes_the_version_before_it(listing: Listing) -> None:
    first, second, *others = [version for version, _ in listing]
    assert (first.document_id, first.version_id, first.supersedes) == ("doc_syn_007_01", "v1", None)
    assert (second.document_id, second.version_id, second.supersedes) == (
        "doc_syn_007_01",
        "v2",
        "v1",
    )
    assert second.recorded_at > first.recorded_at
    assert first.effective_at is not None and first.effective_at <= first.recorded_at
    assert all(version.supersedes is None for version in others)


def test_a_laboratory_table_is_known_only_with_its_last_result() -> None:
    bundle = copy.deepcopy(BUNDLES["patient_syn_02"])
    _, results = laboratory_panels(bundle)
    (extension,) = [e for e in results[1]["extension"] if e["url"] == RECORDED_AT_URL]
    extension["valueInstant"] = READ_AT.isoformat()
    (table,) = [
        version
        for version, _ in read_patient_documents(DOCUMENTS, bundle)
        if version.document_id == "labdoc_syn_02"
    ]
    assert (table.recorded_at, table.effective_at) == (READ_AT, None)


def test_a_file_that_the_corpus_does_not_know_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "tenant_alpha" / PATIENT
    folder.mkdir(parents=True)
    bundle: CorpusBundle = BUNDLES[PATIENT]
    for name in ("doc_syn_999_01.v1.r1.pdf", "doc_syn_007_01.v9.r1.pdf", "no-version.r1.pdf"):
        (folder / name).write_bytes(b"%PDF-")
        with pytest.raises(ValidationError):
            read_patient_documents(tmp_path, bundle)
        (folder / name).unlink()


def test_a_whole_source_is_ingested_and_a_repeated_run_writes_nothing(
    env: Environment, listing: Listing
) -> None:
    result = ingest(env, listing)
    assert [(o.document_id, o.version_id) for o in result.outcomes] == [
        (v.document_id, v.version_id) for v, _ in listing
    ]
    assert not any(outcome.needs_attention for outcome in result.outcomes)
    before, calls = env.stored(), env.parser.calls
    ingest(env, listing)
    assert env.stored() == before
    assert env.parser.calls == calls


def test_a_bad_file_does_not_stop_the_others(env: Environment, listing: Listing) -> None:
    hostile = (H2 / "hostile/active_script.pdf").read_bytes()
    wrong = version_of(hostile, SCOPE, document_id="doc_wrong", size_bytes=1)
    files = (
        (version_of(hostile, SCOPE, document_id="doc_hostile"), hostile),
        (wrong, hostile),
        listing[-1],
    )
    outcomes = ingest(env, files).outcomes
    assert [(o.state, o.reason, o.needs_attention) for o in outcomes] == [
        (DocumentState.FAILED, "script", True),
        (None, "content_mismatch", True),
        (DocumentState.UNEMBEDDED, None, False),
    ]


def test_a_listing_that_is_not_believed_ingests_nothing(env: Environment, listing: Listing) -> None:
    ingest(env, listing[2:])
    before = env.stored()
    new = replace(listing[0][0], document_id="doc_new"), listing[0][1]
    with pytest.raises(DeletionFuseError):
        ingest(env, (new,))
    assert env.stored() == before


def test_a_withdrawn_document_is_not_ingested_when_it_comes_back(
    env: Environment, listing: Listing
) -> None:
    gone = listing[-1][0].document_id
    ingest(env, listing)
    assert ingest(env, listing[:-1]).withdrawn == (gone,)
    before = env.stored()
    result = ingest(env, listing, READ_AT + timedelta(seconds=1))
    assert result.returned == (gone,)
    assert gone not in {outcome.document_id for outcome in result.outcomes}
    assert env.stored() == before


def test_an_outage_stops_the_run_and_the_next_one_continues(
    env: Environment, listing: Listing
) -> None:
    env.parser.answer = UpstreamUnavailableError()
    with pytest.raises(UpstreamUnavailableError):
        ingest(env, listing)
    env.parser.answer = None
    assert not any(outcome.needs_attention for outcome in ingest(env, listing).outcomes)


class CommandLine:
    def __init__(self, env: Environment) -> None:
        self.env = env

    def __call__(self, *patients: str) -> tuple[int, dict[str, Any]]:
        arguments = [part for patient in patients for part in ("--patient", patient)]
        result = CliRunner().invoke(app, ["ingest-documents", *arguments])
        return result.exit_code, json.loads(result.output.splitlines()[-1])


@pytest.fixture
def run(env: Environment, monkeypatch: pytest.MonkeyPatch) -> CommandLine:
    """The command with the local repository, store and parser in place of the live ones."""
    monkeypatch.setenv("CAREEVIDENCE_PARSER_IMAGE", f"sha256:{'0' * 64}")
    monkeypatch.setattr(command, "open_document_repository", lambda _url, _clock: env.repository)
    monkeypatch.setattr(command, "open_s3_object_store", lambda _settings: env.objects)
    monkeypatch.setattr(docling, "DoclingParser", lambda _run: env.parser)
    return CommandLine(env)


def test_the_command_ingests_only_the_chosen_patient(run: CommandLine, listing: Listing) -> None:
    code, summary = run(PATIENT)
    assert code == 0
    assert summary == {
        "documents": {"UNEMBEDDED": len(listing)},
        "attention": [],
        "withdrawn": [],
        "returned": [],
        "refused_listings": [],
    }
    rows = run.env.stored()["document"]
    assert Counter(PATIENT in row for row in rows) == {True: len(rows)}


def test_the_command_fails_when_a_document_needs_attention(run: CommandLine) -> None:
    run.env.parser.answer = parsed_with("")
    code, summary = run(PATIENT)
    assert code == 1
    assert set(summary["documents"]) == {"INCOMPLETE"}
    assert {item["coverage"] for item in summary["attention"]} == {0.0}


def test_the_command_reports_a_listing_that_is_not_believed(run: CommandLine) -> None:
    content = (H2 / "hostile/active_script.pdf").read_bytes()
    for name in ("a", "b", "c", "d"):
        version = version_of(content, SCOPE, document_id=f"doc_{name}", recorded_at=DAY)
        run.env.repository.add_version(SCOPE, version)
    code, summary = run(PATIENT)
    assert code == 1
    assert summary["refused_listings"] == [PATIENT]


def test_the_command_says_what_is_missing(
    run: CommandLine, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run("patient_syn_99") == (1, {"error": "A patient is not in the corpus."})
    run.env.parser.answer = UpstreamUnavailableError()
    assert run(PATIENT) == (1, {"error": "The data source is unavailable."})
    monkeypatch.delenv("CAREEVIDENCE_PARSER_IMAGE")
    code, summary = run(PATIENT)
    assert code == 1
    assert "CAREEVIDENCE_PARSER_IMAGE" in summary["error"]
