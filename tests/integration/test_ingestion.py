"""The command on real PostgreSQL, Garage and the parser container. A missing one is a failure.

Run it with ``uv run poe postgres-up``, ``uv run poe objects-up``, ``uv run poe parser-models``,
``uv run poe parser-build`` and ``uv run poe test-documents``. The workflow ``Document Parser``
does the same.

The citation tests at the end read what the command stored through the API, with its own wiring.
No code stores a citation before H5, so the fixture ``cited`` does it with the application login.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from typer.testing import CliRunner

from careevidence.adapters.config import Settings
from careevidence.adapters.db import audit_event_table, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import S3ObjectStore, open_s3_object_store
from careevidence.api.app import create_app
from careevidence.cli.main import app
from careevidence.domain.documents import version_as_of
from careevidence.domain.evidence import EvidenceRef, PageLocator
from careevidence.domain.fhir import FhirScope
from careevidence.evidence.locator import cite_chunk
from careevidence.ingestion.text_layer import read_text_layer
from tests.contract.evidence_support import headers
from tests.integration.conftest import PostgresDatabase
from tests.integration.test_docling import TAG
from tests.integration.test_object_store import ACCESS_KEY, SECRET_KEY

pytestmark = pytest.mark.integration

TABLE_PATIENT = FhirScope("actor_1", "tenant_alpha", "patient_syn_02")
CORRECTED_PATIENT = FhirScope("actor_1", "tenant_alpha", "patient_syn_04")
EXPECTED = 11  # originals of the two patients
H2 = Path("data/fixtures/h2")
TABLE = (TABLE_PATIENT, "labdoc_syn_02", "v1")
OLD, NEW = ((CORRECTED_PATIENT, "doc_syn_007_01", version) for version in ("v1", "v2"))

type Source = tuple[FhirScope, str, str]


def _ingest() -> tuple[int, dict[str, Any]]:
    arguments = ["ingest-documents"]
    for scope in (TABLE_PATIENT, CORRECTED_PATIENT):
        arguments += ["--patient", scope.patient_id]
    result = CliRunner().invoke(app, arguments)
    return result.exit_code, json.loads(result.output.splitlines()[-1])


@pytest.fixture(scope="module")
def objects() -> S3ObjectStore:
    credentials: dict[str, Any] = {
        "object_store_access_key": ACCESS_KEY,
        "object_store_secret_key": SecretStr(SECRET_KEY),
    }
    return open_s3_object_store(Settings(**credentials))


@pytest.fixture(scope="module")
def first_run(postgres: PostgresDatabase) -> Iterator[tuple[int, dict[str, Any]]]:
    """Run the command once with the application login. The settings stay for the module."""
    inspect = ["docker", "image", "inspect", "--format", "{{.Id}}", TAG]
    image = subprocess.run(inspect, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603
    with pytest.MonkeyPatch.context() as patch:
        url = postgres.app.url.render_as_string(hide_password=False)
        patch.setenv("CAREEVIDENCE_DATABASE_URL", url)
        patch.setenv("CAREEVIDENCE_OBJECT_STORE_ACCESS_KEY", ACCESS_KEY)
        patch.setenv("CAREEVIDENCE_OBJECT_STORE_SECRET_KEY", SECRET_KEY)
        patch.setenv("CAREEVIDENCE_PARSER_IMAGE", image)
        yield _ingest()


@pytest.fixture
def repository(postgres: PostgresDatabase) -> SqlDocumentRepository:
    return SqlDocumentRepository(postgres.app, SystemClock())


def _stored(postgres: PostgresDatabase, objects: S3ObjectStore) -> dict[str, list[Any]]:
    with postgres.admin.connect() as connection:
        rows: dict[str, list[Any]] = {
            table.name: sorted(map(tuple, connection.execute(select(table))), key=repr)
            for table in metadata.sorted_tables
        }
    return {**rows, "objects": list(objects.list_keys("tenant_alpha"))}


def test_every_document_reaches_the_last_state(first_run: tuple[int, dict[str, Any]]) -> None:
    code, summary = first_run
    assert summary["attention"] == []
    assert summary["documents"] == {"UNEMBEDDED": EXPECTED}
    assert code == 0


@pytest.mark.usefixtures("first_run")
def test_a_repeated_run_creates_no_row_object_or_event(
    postgres: PostgresDatabase, objects: S3ObjectStore
) -> None:
    before = _stored(postgres, objects)
    assert len(before["document_version"]) == EXPECTED
    assert len(before["outbox_event"]) == 4 * EXPECTED
    assert _ingest()[0] == 0
    assert _stored(postgres, objects) == before


@pytest.mark.usefixtures("first_run")
def test_a_value_of_the_table_is_in_a_chunk_that_points_at_its_row(
    repository: SqlDocumentRepository,
) -> None:
    key = (TABLE_PATIENT, "labdoc_syn_02", "v1")
    tables = [block for block in repository.get_parsed(*key).blocks if block.cells]
    children = [child for parent in repository.get_chunks(*key) for child in parent.children]
    assert tables
    for table in tables:
        for cell in table.cells:
            assert any(
                cell.text in child.text and source.block_id == table.block_id
                for child in children
                for source in child.sources
            )


@pytest.mark.usefixtures("first_run")
def test_the_old_version_stays_readable_before_its_correction(
    repository: SqlDocumentRepository, objects: S3ObjectStore
) -> None:
    versions = repository.list_versions(CORRECTED_PATIENT, "doc_syn_007_01")
    first, second = versions
    before = second.recorded_at - timedelta(microseconds=1)
    assert version_as_of(versions, before, tombstoned_at=None) == first
    assert version_as_of(versions, second.recorded_at, tombstoned_at=None) == second
    assert objects.read(first) != objects.read(second)
    assert repository.get_chunks(CORRECTED_PATIENT, "doc_syn_007_01", "v1")


@dataclass(frozen=True)
class Cited:
    """The API as it starts in production, and the citations of three ingested documents."""

    client: TestClient
    citations: dict[Source, tuple[EvidenceRef, ...]]

    def read(self, citation: EvidenceRef, **identity: str) -> tuple[int, dict[str, Any]]:
        who = headers(**{"patients": citation.patient_id, **identity})
        response = self.client.get(f"/v1/evidence/{citation.evidence_id}", headers=who)
        return response.status_code, response.json()


@pytest.fixture(scope="module")
def cited(first_run: tuple[int, dict[str, Any]], postgres: PostgresDatabase) -> Cited:
    assert first_run[0] == 0
    repository = SqlDocumentRepository(postgres.app, SystemClock())
    citations: dict[Source, tuple[EvidenceRef, ...]] = {}
    for source in (TABLE, OLD, NEW):
        version, parsed = repository.get_version(*source), repository.get_parsed(*source)
        children = [c for parent in repository.get_chunks(*source) for c in parent.children]
        found = {c.evidence_id: c for child in children for c in cite_chunk(version, parsed, child)}
        for citation in found.values():
            repository.add_evidence(source[0], citation)
        citations[source] = tuple(found.values())
    return Cited(TestClient(create_app(Settings())), citations)


def _original(source: Source) -> bytes:
    scope, document_id, version_id = source
    folder = H2 / "documents" / scope.tenant_id / scope.patient_id
    return (folder / f"{document_id}.{version_id}.r1.pdf").read_bytes()


def _true_cells() -> dict[tuple[int, int], dict[str, Any]]:
    """The cells that the renderer drew. The parser never saw them."""
    lines = (H2 / "truth/train.jsonl").read_text("utf-8").splitlines()
    (record,) = [r for r in map(json.loads, lines) if r["path"].endswith("labdoc_syn_02.v1.r1.pdf")]
    return {(cell["row"], cell["column"]): cell for cell in record["cells"]}


def test_every_cell_citation_opens_at_the_true_value_and_place(cited: Cited) -> None:
    truth, served = _true_cells(), set()
    for citation in cited.citations[TABLE]:
        status, body = cited.read(citation)
        assert status == 200
        if body["locator"]["cell"] is None:
            continue
        place = tuple(body["locator"]["cell"])
        cell = truth[place]
        assert (body["quote"], body["locator"]["page"]) == (cell["text"], cell["page"])
        x0, y0, x1, y1 = cell["box"]
        left, top, right, bottom = body["locator"]["box"]
        assert left <= (x0 + x1) / 2 <= right
        assert top <= (y0 + y1) / 2 <= bottom
        served.add(place)
    assert served == {place for place in truth if place[0] > 0}


def test_every_text_citation_is_on_its_page_of_the_original(cited: Cited) -> None:
    """The text layer is read again from the committed file, without the parser."""
    for source, citations in cited.citations.items():
        content = _original(source)
        pages = ["".join(page.split()) for page in read_text_layer(content)]
        texts = [c for c in citations if isinstance(c.locator, PageLocator) and not c.locator.cell]
        assert texts
        for citation in texts:
            status, body = cited.read(citation)
            assert status == 200
            assert (body["source_id"], body["source_version"]) == source[1:]
            assert body["source_sha256"] == hashlib.sha256(content).hexdigest()
            assert "".join(body["quote"].split()) in pages[body["locator"]["page"] - 1]


def test_a_citation_leads_to_the_original_also_after_a_correction(cited: Cited) -> None:
    for source in (TABLE, OLD, NEW):
        _, body = cited.read(cited.citations[source][0])
        url = f"/v1/documents/{body['source_id']}/versions/{body['source_version']}/content"
        response = cited.client.get(url, headers=headers(source[0].patient_id))
        assert (response.status_code, response.content) == (200, _original(source))
    assert _original(OLD) != _original(NEW)


def test_the_case_lists_the_citations_of_its_patient_only(cited: Cited) -> None:
    who = headers(TABLE_PATIENT.patient_id)
    case_id = cited.client.get("/v1/cases", headers=who).json()["items"][0]["case_id"]
    found: list[str] = []
    after: str | None = None
    while after is not None or not found:
        query = {"limit": "7", **({} if after is None else {"after": after})}
        page = cited.client.get(f"/v1/cases/{case_id}/evidence", params=query, headers=who).json()
        found += [item["evidence_id"] for item in page["items"]]
        after = page["next_after"]
    assert found == sorted(citation.evidence_id for citation in cited.citations[TABLE])


def test_a_stored_citation_is_hidden_from_everyone_else_and_audited(
    cited: Cited, postgres: PostgresDatabase
) -> None:
    citation = cited.citations[TABLE][0]
    absent = cited.client.get(f"/v1/evidence/ev_{'0' * 40}", headers=headers())
    assert absent.status_code == 404
    others: list[dict[str, str]] = [
        {"tenant": "tenant_beta"},
        {"patients": CORRECTED_PATIENT.patient_id},
        {"patients": ""},
    ]
    assert cited.read(citation)[0] == 200
    for identity in others:
        assert cited.read(citation, **identity) == (404, absent.json())
    table = audit_event_table
    query = (
        select(table.c.tenant_id, table.c.outcome)
        .where(table.c.resource_ref == citation.evidence_id)
        .order_by(table.c.created_at.desc())
        .limit(4)
    )
    with postgres.admin.connect() as connection:
        events = [tuple(row) for row in connection.execute(query)]
    alpha, beta = "tenant_alpha", "tenant_beta"
    assert events == [(alpha, "denied"), (alpha, "denied"), (beta, "denied"), (alpha, "allowed")]


def test_a_stored_citation_can_be_drawn_on_its_page(cited: Cited, tmp_path: Path) -> None:
    citation = next(
        c
        for c in cited.citations[TABLE]
        if isinstance(c.locator, PageLocator) and c.locator.cell == (1, 1)
    )
    output = tmp_path / "page.png"
    arguments = ["draw-evidence", citation.evidence_id, "--tenant", citation.tenant_id]
    arguments += ["--patient", citation.patient_id, "--output", str(output)]
    assert CliRunner().invoke(app, arguments).exit_code == 0
    assert output.read_bytes().startswith(b"\x89PNG")
