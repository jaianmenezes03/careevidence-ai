"""Nobody learns about a citation they may not read, and an altered one is never served."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Table, select, update

from careevidence.adapters.db import (
    audit_event_table,
    document_block_table,
    document_version_table,
    evidence_reference_table,
)
from careevidence.domain.audit import AuditEvent
from careevidence.domain.documents import DocumentState
from careevidence.domain.errors import QuarantineReason, UpstreamUnavailableError, ValidationError
from careevidence.domain.evidence import EvidenceRef, FhirLocator
from careevidence.domain.fhir import FhirReference
from tests.contract.evidence_support import QUOTE, SCOPE, EvidenceApi, headers, open_api

pytestmark = pytest.mark.security

MISSING_EVIDENCE = f"/v1/evidence/ev_{'0' * 40}"
MISSING_CONTENT = "/v1/documents/doc_missing/versions/v1/content"


@pytest.fixture
def api(tmp_path: Path) -> Iterator[EvidenceApi]:
    opened = open_api(tmp_path)
    yield opened
    opened.engine.dispose()


def _change(api: EvidenceApi, table: Table, **values: Any) -> None:
    with api.engine.begin() as connection:
        connection.execute(update(table).values(values))


def _assert_hidden(api: EvidenceApi, identity: dict[str, str]) -> None:
    """Both routes answer exactly like a record that does not exist, and record the refusal."""
    before = len(api.audit())
    pairs = ((api.evidence_url, MISSING_EVIDENCE), (api.content_url, MISSING_CONTENT))
    for url, missing in pairs:
        denied = api.client.get(url, headers=identity)
        absent = api.client.get(missing, headers=headers())
        assert denied.status_code == absent.status_code == 404
        assert denied.content == absent.content
        assert denied.headers == absent.headers
    assert [row[3] for row in api.audit()[before:]] == ["denied"] * 4


@pytest.mark.parametrize(
    "identity",
    [
        headers(tenant="tenant_beta"),
        headers(tenant="tenant_unknown"),
        headers(tenant="not a tenant"),
        headers("patient_syn_01"),
        headers(""),
        headers("not a patient"),
        headers(role="ingestion_operator"),
    ],
    ids=["tenant", "unknown tenant", "bad tenant", "patient", "empty", "bad patient", "role"],
)
def test_a_caller_without_access_gets_the_answer_for_missing(
    api: EvidenceApi, identity: dict[str, str]
) -> None:
    pairs = ((api.evidence_url, MISSING_EVIDENCE), (api.content_url, MISSING_CONTENT))
    for url, missing in pairs:
        denied = api.client.get(url, headers=identity)
        absent = api.client.get(missing, headers=headers())
        assert (denied.status_code, denied.content) == (404, absent.content)
        assert denied.headers == absent.headers


def test_denials_are_recorded(api: EvidenceApi) -> None:
    _assert_hidden(api, headers("patient_syn_01"))


def test_a_quarantined_document_is_hidden_from_its_own_reader(api: EvidenceApi) -> None:
    _change(
        api,
        document_version_table,
        state=DocumentState.FAILED.value,
        failure_reason=QuarantineReason.SCRIPT.value,
    )
    _assert_hidden(api, headers())


def test_an_unfinished_document_is_hidden(api: EvidenceApi) -> None:
    _change(api, document_version_table, state=DocumentState.INCOMPLETE.value)
    _assert_hidden(api, headers())


def test_a_citation_that_cannot_be_checked_yet_is_hidden(api: EvidenceApi) -> None:
    """It names a stored document and a FHIR record that does not exist."""
    reference = FhirReference.parse("Observation/obs.1/_history/1")
    citation = EvidenceRef(
        SCOPE.tenant_id,
        SCOPE.patient_id,
        api.version.document_id,
        api.version.version_id,
        api.version.content_sha256,
        FhirLocator(reference, "/value"),
    )
    api.repository.add_evidence(SCOPE, citation)
    response = api.client.get(f"/v1/evidence/{citation.evidence_id}", headers=headers())
    assert response.status_code == 404


def test_the_longest_ids_fit_in_the_audit(api: EvidenceApi) -> None:
    url = f"/v1/documents/{'d' * 64}/versions/{'v' * 64}/content"
    assert api.client.get(url, headers=headers()).status_code == 404
    ((_, _, resource, outcome),) = api.audit()
    assert resource.startswith("sha256:")
    assert outcome == "denied"


@pytest.mark.parametrize("evidence_id", ["ev_1", "Danette Kris", "ev_" + "A" * 40, "x" * 500])
def test_an_unexpected_id_is_hidden_and_not_copied_to_the_audit(
    api: EvidenceApi, evidence_id: str
) -> None:
    assert api.client.get(f"/v1/evidence/{evidence_id}", headers=headers()).status_code == 404
    assert (
        api.client.get(
            f"/v1/documents/{evidence_id}/versions/v 1/content", headers=headers()
        ).status_code
        == 404
    )
    assert [row[2:] for row in api.audit()] == [("invalid_id", "denied")] * 2


@pytest.mark.parametrize(
    ("table", "values"),
    [
        (evidence_reference_table, {"locator_json": "not json"}),
        (evidence_reference_table, {"locator_json": "[1]"}),
        (evidence_reference_table, {"source_id": "labdoc_syn_02", "source_sha256": "f" * 64}),
        (document_block_table, {"cells_json": "[]", "kind": "paragraph"}),
        (document_block_table, {"cells_json": "[]"}),
    ],
    ids=["locator text", "locator shape", "hash", "cells gone", "broken block"],
)
def test_an_altered_record_is_refused(
    api: EvidenceApi, table: Table, values: dict[str, Any]
) -> None:
    with api.engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.execute(update(table).values(values))
        connection.commit()
    response = api.client.get(api.evidence_url, headers=headers())
    assert response.status_code == 502
    assert QUOTE not in response.text
    assert [row[3] for row in api.audit()] == ["invalid"]


@pytest.mark.parametrize("change", ["text", "box", "position"])
def test_a_changed_source_cell_is_refused(api: EvidenceApi, change: str) -> None:
    table = document_block_table
    with api.engine.begin() as connection:
        query = select(table.c.cells_json).where(table.c.kind == "table")
        cells = str(connection.execute(query).scalar_one())
        row = next(cell for cell in json.loads(cells) if cell[2] == QUOTE)
        old = json.dumps(row, separators=(",", ":"))
        changed = list(row)
        if change == "text":
            changed[2] = "74.57"
        elif change == "box":
            changed[3] = [row[3][0], row[3][1], row[3][2], row[3][3] + 0.001]
        else:
            changed[0] = 99
        assert old in cells
        altered = cells.replace(old, json.dumps(changed, separators=(",", ":")))
        connection.execute(update(table).where(table.c.kind == "table").values(cells_json=altered))
    assert api.client.get(api.evidence_url, headers=headers()).status_code == 502
    assert [row[3] for row in api.audit()] == ["invalid"]


@pytest.mark.parametrize("damage", ["changed", "removed"])
def test_changed_or_lost_content_is_never_returned(api: EvidenceApi, damage: str) -> None:
    (path,) = [p for p in api.objects_root.rglob("*") if p.is_file()]
    if damage == "changed":
        path.write_bytes(path.read_bytes()[:-1] + b"?")
    else:
        path.unlink()
    response = api.client.get(api.content_url, headers=headers())
    assert response.status_code == 502
    assert response.headers["content-type"] == "application/problem+json"
    assert [row[3] for row in api.audit()] == ["invalid"]


class BrokenAudit:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def record(self, event: AuditEvent) -> None:
        raise self.error


@pytest.mark.parametrize(
    ("error", "status"),
    [(UpstreamUnavailableError(), 502), (ValidationError("no"), 502), (RuntimeError(), 500)],
    ids=["down", "refused", "bug"],
)
def test_no_audit_no_data(tmp_path: Path, error: Exception, status: int) -> None:
    api = open_api(tmp_path, BrokenAudit(error))
    for url in (api.evidence_url, api.content_url):
        response = api.client.get(url, headers=headers())
        assert response.status_code == status
        assert QUOTE not in response.text
        assert b"%PDF" not in response.content
    api.engine.dispose()


def test_a_failed_audit_does_not_change_a_refusal(tmp_path: Path) -> None:
    api = open_api(tmp_path, BrokenAudit(UpstreamUnavailableError()))
    assert api.client.get(api.evidence_url, headers=headers("")).status_code == 404
    api.engine.dispose()


def test_a_caller_that_the_audit_cannot_name_gets_no_data(api: EvidenceApi) -> None:
    identity = {**headers(), "X-Dev-Actor-Id": "a" * 65}
    assert api.client.get(api.evidence_url, headers=identity).status_code == 502
    assert api.audit() == []


def test_the_audit_holds_no_quote(api: EvidenceApi) -> None:
    api.client.get(api.evidence_url, headers=headers())
    with api.engine.connect() as connection:
        (row,) = connection.execute(audit_event_table.select()).all()
    assert QUOTE not in str(row)
    assert (row.actor_id, row.correlation_id) == ("actor_1", "req_fixed")
