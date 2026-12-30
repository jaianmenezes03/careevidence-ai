"""The versions of a document and their differences, never cut and never with a verdict."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import update

from careevidence.adapters.config import Settings
from careevidence.adapters.db import document_version_table
from careevidence.api.app import create_app
from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    DocumentState,
    NormalizedBox,
    ParsedDocument,
)
from careevidence.evidence import comparison
from careevidence.evidence.comparison import (
    MAX_PASSAGES,
    ComparisonLimitError,
    compare_documents,
)
from careevidence.ingestion.chunking import split_document
from tests.contract.evidence_support import PARSED, QUOTE, SCOPE, EvidenceApi, headers, open_api

pytestmark = pytest.mark.contract

DOCUMENT = "labdoc_syn_02"
VERSIONS = f"/v1/documents/{DOCUMENT}/versions"
COMPARISON = f"/v1/documents/{DOCUMENT}/comparison"
CORRECTED = "74.60"
BOX = NormalizedBox(0.1, 0.1, 0.2, 0.2)


def _corrected() -> ParsedDocument:
    """The same page with one other value in its table and one paragraph more."""
    blocks = [
        replace(
            block,
            cells=tuple(
                replace(cell, text=CORRECTED) if cell.text == QUOTE else cell
                for cell in block.cells
            ),
        )
        for block in PARSED.blocks
    ]
    note = DocumentBlock("block_note", BlockKind.PARAGRAPH, 1, BOX, "Corrected report")
    return replace(PARSED, blocks=(*blocks, note))


def _add_version(api: EvidenceApi, parsed: ParsedDocument, state: DocumentState) -> None:
    version = replace(
        api.version,
        version_id="v2",
        content_sha256="b" * 64,
        recorded_at=api.version.recorded_at + timedelta(days=1),
        supersedes="v1",
    )
    key = (SCOPE, DOCUMENT, "v2")
    api.repository.add_version(SCOPE, version)
    api.repository.save_parsed(*key, parsed)
    api.repository.save_chunks(*key, split_document(version, parsed))
    if state is not DocumentState.INCOMPLETE:
        api.repository.set_state(*key, state)


@pytest.fixture
def api(tmp_path: Path) -> Iterator[EvidenceApi]:
    opened = open_api(tmp_path)
    _add_version(opened, _corrected(), DocumentState.UNEMBEDDED)
    yield opened
    opened.engine.dispose()


def _compare(
    api: EvidenceApi, before: str = "v1", after: str = "v2", who: dict[str, str] | None = None
) -> httpx.Response:
    query = {"before": before, "after": after}
    return api.client.get(COMPARISON, params=query, headers=who or headers())


def _versions(api: EvidenceApi) -> dict[str, Any]:
    response = api.client.get(VERSIONS, headers=headers())
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body: dict[str, Any] = response.json()
    return body


def test_the_versions_come_with_their_dates_and_the_one_in_force(api: EvidenceApi) -> None:
    body = _versions(api)
    assert (body["document_id"], body["in_force"], body["withdrawn_at"]) == (DOCUMENT, "v2", None)
    found = [(v["version_id"], v["recorded_at"], v["supersedes"]) for v in body["versions"]]
    assert found == [("v1", "2026-03-01T00:00:00Z", None), ("v2", "2026-03-02T00:00:00Z", "v1")]
    assert api.audit() == [("tenant_alpha", "document.list_versions", DOCUMENT, "allowed")]


def test_a_withdrawn_document_has_a_history_and_nothing_in_force(api: EvidenceApi) -> None:
    api.repository.tombstone(SCOPE, DOCUMENT, datetime(2026, 4, 1, tzinfo=UTC))
    body = _versions(api)
    assert (body["in_force"], body["withdrawn_at"]) == (None, "2026-04-01T00:00:00Z")
    assert len(body["versions"]) == 2


def test_an_old_version_never_stands_in_for_one_that_cannot_be_read(tmp_path: Path) -> None:
    api = open_api(tmp_path)
    _add_version(api, _corrected(), DocumentState.INCOMPLETE)
    body = _versions(api)
    assert [v["version_id"] for v in body["versions"]] == ["v1"]
    assert body["in_force"] is None
    assert _compare(api).status_code == 404
    api.engine.dispose()


def test_only_the_changed_row_and_the_new_paragraph_differ(api: EvidenceApi) -> None:
    response = _compare(api)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert (body["before"]["version_id"], body["after"]["version_id"]) == ("v1", "v2")
    assert body["same_parser"] is True
    row, note = body["changes"]
    (old,), (new,) = row["before"], row["after"]
    assert QUOTE in old["text"].split(" | ")
    assert old["text"].replace(QUOTE, CORRECTED) == new["text"]
    assert note["before"] == []
    assert note["after"] == [{"page": 1, "box": [0.1, 0.1, 0.2, 0.2], "text": "Corrected report"}]
    cell = next(c for block in PARSED.blocks for c in block.cells if c.text == QUOTE)
    x0, y0, x1, y1 = old["box"]
    assert x0 <= cell.box.x0 < cell.box.x1 <= x1
    assert y0 <= cell.box.y0 < cell.box.y1 <= y1
    rows = sum(len({c.row for c in block.cells}) or 1 for block in PARSED.blocks)
    assert body["unchanged"] == rows - 1
    name = f"{DOCUMENT}/v1/v2"
    assert api.audit() == [("tenant_alpha", "document.compare_versions", name, "allowed")]


def test_the_other_direction_swaps_the_sides(api: EvidenceApi) -> None:
    forward, back = _compare(api).json(), _compare(api, "v2", "v1").json()
    swapped = [{"before": c["after"], "after": c["before"]} for c in back["changes"]]
    assert swapped == forward["changes"]


def test_a_version_equals_itself(api: EvidenceApi) -> None:
    assert _compare(api, "v1", "v1").json()["changes"] == []


def test_another_parser_is_said(tmp_path: Path) -> None:
    api = open_api(tmp_path)
    _add_version(api, replace(PARSED, parser_version="other"), DocumentState.UNEMBEDDED)
    body = _compare(api).json()
    assert (body["same_parser"], body["changes"]) == (False, [])
    api.engine.dispose()


def test_versions_too_long_to_compare_are_an_error_and_audited(
    api: EvidenceApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(comparison, "MAX_PASSAGES", 1)
    response = _compare(api)
    assert response.status_code == 400
    assert response.json()["type"].endswith("comparison_limit")
    assert QUOTE not in response.text
    assert [row[3] for row in api.audit()] == ["allowed"]


def _document(texts: list[str]) -> ParsedDocument:
    blocks = tuple(
        DocumentBlock(f"block_{number}", BlockKind.PARAGRAPH, 1, BOX, text)
        for number, text in enumerate(texts)
    )
    return replace(PARSED, blocks=blocks)


def test_the_limit_is_the_longest_side() -> None:
    full, over = _document(["a"] * MAX_PASSAGES), _document(["a"] * (MAX_PASSAGES + 1))
    assert compare_documents(full, full).unchanged == MAX_PASSAGES
    for pair in ((full, over), (over, full)):
        with pytest.raises(ComparisonLimitError):
            compare_documents(*pair)


@pytest.mark.security
@pytest.mark.parametrize(
    "identity",
    [headers(tenant="tenant_beta"), headers("patient_syn_01"), headers(""), headers("bad id")],
    ids=["tenant", "patient", "empty", "bad patient"],
)
def test_a_document_of_someone_else_is_like_a_missing_one(
    api: EvidenceApi, identity: dict[str, str]
) -> None:
    query = {"before": "v1", "after": "v2"}
    for url in (VERSIONS, COMPARISON):
        missing = url.replace(DOCUMENT, "doc_missing")
        denied = api.client.get(url, params=query, headers=identity)
        absent = api.client.get(missing, params=query, headers=headers())
        assert (denied.status_code, denied.content) == (404, absent.content)
    assert {row[3] for row in api.audit()} == {"denied"}


@pytest.mark.security
def test_a_document_without_a_readable_version_is_hidden(api: EvidenceApi) -> None:
    with api.engine.begin() as connection:
        values = {"state": DocumentState.FAILED.value, "failure_reason": "script"}
        connection.execute(update(document_version_table).values(values))
    assert api.client.get(VERSIONS, headers=headers()).status_code == 404
    assert _compare(api).status_code == 404


@pytest.mark.security
def test_an_unexpected_id_is_not_copied_to_the_audit(api: EvidenceApi) -> None:
    assert _compare(api, before="Danette Kris").status_code == 404
    assert (
        api.client.get("/v1/documents/Danette Kris/versions", headers=headers()).status_code == 404
    )
    assert [row[2:] for row in api.audit()] == [("invalid_id", "denied")] * 2


@pytest.mark.security
def test_the_comparison_needs_an_identity_and_a_store(api: EvidenceApi) -> None:
    query = {"before": "v1", "after": "v2"}
    assert api.client.get(COMPARISON, params=query).status_code == 401
    without_store = type(api.client)(create_app(Settings()))
    answer = without_store.get(COMPARISON, params=query, headers=headers())
    assert answer.status_code == 502
