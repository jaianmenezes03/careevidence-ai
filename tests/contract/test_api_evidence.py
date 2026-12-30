"""The evidence and content routes over a real store, with recorded parser output."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from typer.testing import CliRunner

from careevidence.adapters.config import Settings
from careevidence.adapters.db import document_version_table
from careevidence.adapters.objects import FilesystemObjectStore
from careevidence.api.app import create_app
from careevidence.cli.main import app
from careevidence.domain.documents import DocumentState
from tests.contract.evidence_support import (
    CONTENT,
    PATIENT,
    QUOTE,
    SCOPE,
    EvidenceApi,
    headers,
    open_api,
)

pytestmark = pytest.mark.contract

TRUTH = Path("data/fixtures/h2/truth")


@pytest.fixture
def api(tmp_path: Path) -> Iterator[EvidenceApi]:
    opened = open_api(tmp_path)
    yield opened
    opened.engine.dispose()


def _true_cells() -> set[tuple[int, int, str]]:
    """Read the cells from the truth of the renderer, which the parser never saw."""
    lines = [line for file in TRUTH.glob("*.jsonl") for line in file.read_text("utf-8").split("\n")]
    records = [json.loads(line) for line in lines if line]
    (record,) = [r for r in records if r["path"].endswith("labdoc_syn_02.v1.r1.pdf")]
    return {(cell["row"], cell["column"], cell["text"]) for cell in record["cells"]}


def test_every_citation_of_the_document_is_served_with_its_exact_quote(api: EvidenceApi) -> None:
    served = set()
    for citation in api.citations:
        response = api.client.get(f"/v1/evidence/{citation.evidence_id}", headers=headers())
        assert response.status_code == 200
        body = response.json()
        locator = body["locator"]
        if locator["cell"] is not None:
            served.add((*locator["cell"], body["quote"]))
        assert locator["span"][1] - locator["span"][0] == len(body["quote"])
    assert served == {cell for cell in _true_cells() if cell[0] > 0}


def test_evidence_body_and_audit(api: EvidenceApi) -> None:
    response = api.client.get(api.evidence_url, headers=headers("patient_other,patient_syn_02"))
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert body.pop("locator").keys() == {"kind", "page", "box", "cell", "span"}
    assert body == {
        "evidence_id": api.cell.evidence_id,
        "source_id": "labdoc_syn_02",
        "source_title": None,
        "source_version": "v1",
        "source_sha256": hashlib.sha256(CONTENT).hexdigest(),
        "quote": QUOTE,
        "recorded_at": "2026-03-01T00:00:00Z",
        "effective_at": None,
        "supersedes": None,
    }
    assert api.audit() == [("tenant_alpha", "evidence.read", api.cell.evidence_id, "allowed")]


def test_content_is_the_original_with_safe_headers(api: EvidenceApi) -> None:
    response = api.client.get(api.content_url, headers=headers())
    assert (response.status_code, response.content) == (200, CONTENT)
    expected = {
        "content-type": "application/pdf",
        "content-disposition": 'attachment; filename="labdoc_syn_02.v1.pdf"',
        "cache-control": "private, no-store",
        "content-security-policy": "default-src 'none'; sandbox",
        "cross-origin-resource-policy": "same-origin",
        "x-content-type-options": "nosniff",
    }
    assert expected.items() <= dict(response.headers).items()
    assert api.audit() == [("tenant_alpha", "document.read_content", "labdoc_syn_02/v1", "allowed")]


def test_another_media_type_is_only_a_download(api: EvidenceApi) -> None:
    with api.engine.begin() as connection:
        connection.execute(update(document_version_table).values(media_type="text/html"))
    response = api.client.get(api.content_url, headers=headers())
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"] == 'attachment; filename="labdoc_syn_02.v1"'


def test_the_command_draws_a_citation_once_and_records_both_reads(
    api: EvidenceApi, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    objects = FilesystemObjectStore(api.objects_root)
    monkeypatch.setattr("careevidence.cli.evidence.open_s3_object_store", lambda _: objects)
    monkeypatch.setenv(
        "CAREEVIDENCE_DATABASE_URL", api.engine.url.render_as_string(hide_password=False)
    )
    output = tmp_path / "page.png"

    def run(patient: str) -> int:
        arguments = ["draw-evidence", api.cell.evidence_id, "--tenant", "tenant_alpha"]
        arguments += ["--patient", patient, "--output", str(output)]
        return CliRunner().invoke(app, arguments).exit_code

    assert run("patient_syn_01") == 1
    assert not output.exists()
    assert run(PATIENT) == 0
    image = output.read_bytes()
    assert image.startswith(b"\x89PNG")
    assert [row[1::2] for row in api.audit()] == [
        ("evidence.read", "denied"),
        ("evidence.read", "allowed"),
        ("document.read_content", "allowed"),
    ]
    output.write_bytes(b"mine")
    assert run(PATIENT) == 1
    assert output.read_bytes() == b"mine"


def test_a_withdrawn_document_still_backs_its_citations(api: EvidenceApi) -> None:
    api.repository.tombstone(SCOPE, "labdoc_syn_02", api.version.recorded_at)
    for url in (api.evidence_url, api.content_url):
        assert api.client.get(url, headers=headers()).status_code == 200


def test_ready_documents_are_readable(api: EvidenceApi) -> None:
    with api.engine.begin() as connection:
        connection.execute(update(document_version_table).values(state=DocumentState.READY.value))
    assert api.client.get(api.evidence_url, headers=headers()).status_code == 200


def test_without_a_configured_store_the_routes_say_unavailable() -> None:
    client = TestClient(create_app(Settings(object_store_access_key=None)))
    for url in ("/v1/evidence/ev_1", "/v1/documents/d/versions/v/content"):
        assert client.get(url).status_code == 401
        response = client.get(url, headers=headers())
        assert response.status_code == 502
        assert "credentials" not in response.text
    assert client.get("/healthz").status_code == 200
