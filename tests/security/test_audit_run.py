"""The audit event of a read names its run, and a run never widens what the caller can read."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import select

from careevidence.adapters.db import audit_event_table
from tests.contract.evidence_support import PATIENT, EvidenceApi, headers, open_api

pytestmark = pytest.mark.security

OTHER = "patient_syn_01"
BOTH = headers(f"{PATIENT},{OTHER}")


@pytest.fixture
def api(tmp_path: Path) -> Iterator[EvidenceApi]:
    opened = open_api(tmp_path)
    yield opened
    opened.engine.dispose()


def _start_run(api: EvidenceApi, patient: str) -> str:
    who = headers(patient)
    case_id = api.client.get("/v1/cases", headers=who).json()["items"][0]["case_id"]
    response = api.client.post(
        f"/v1/cases/{case_id}/runs",
        json={"policy_id": "p", "as_of": "2026-07-01T00:00:00Z", "configuration_id": "c"},
        headers={**who, "Idempotency-Key": "audit-1"},
    )
    assert response.status_code == 202
    run_id: str = response.json()["run_id"]
    return run_id


def _links(api: EvidenceApi) -> list[tuple[str, str, str | None]]:
    table = audit_event_table
    with api.engine.connect() as connection:
        rows = connection.execute(select(table.c.action, table.c.outcome, table.c.run_id))
        return [(row.action, row.outcome, row.run_id) for row in rows]


def _reads(api: EvidenceApi) -> dict[str, str]:
    document = f"/v1/documents/{api.version.document_id}"
    return {
        "evidence.read": api.evidence_url,
        "document.read_content": api.content_url,
        "document.list_versions": f"{document}/versions",
        "document.compare_versions": f"{document}/comparison?before=v1&after=v1",
    }


def _in_run(url: str, run_id: str) -> str:
    return f"{url}{'&' if '?' in url else '?'}run_id={run_id}"


def test_every_read_of_a_run_names_it(api: EvidenceApi) -> None:
    run_id = _start_run(api, PATIENT)
    urls = {action: _in_run(url, run_id) for action, url in _reads(api).items()}
    urls["case_graph.read"] = f"/v1/runs/{run_id}/evidence-graph"
    for url in urls.values():
        assert api.client.get(url, headers=headers()).status_code == 200
    assert _links(api) == [(action, "allowed", run_id) for action in urls]


def test_a_read_outside_a_run_names_none(api: EvidenceApi) -> None:
    for url in _reads(api).values():
        assert api.client.get(url, headers=headers()).status_code == 200
    assert {run_id for _, _, run_id in _links(api)} == {None}


def test_a_run_reads_only_its_own_patient(api: EvidenceApi) -> None:
    """The caller may read both patients, but not one of them through the run of the other."""
    run_id = _start_run(api, OTHER)
    for action, url in _reads(api).items():
        assert api.client.get(url, headers=BOTH).status_code == 200
        assert api.client.get(_in_run(url, run_id), headers=BOTH).status_code == 404
        assert _links(api)[-1] == (action, "denied", run_id)


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden run", "unknown run"])
def test_a_run_that_cannot_be_opened_is_refused_and_not_copied(
    api: EvidenceApi, hidden: bool
) -> None:
    run_id = _start_run(api, OTHER) if hidden else "Danette Kris"
    missing = api.client.get(f"/v1/evidence/ev_{'0' * 40}", headers=headers())
    for action, url in _reads(api).items():
        response = api.client.get(_in_run(url, run_id), headers=headers())
        assert (response.status_code, response.content) == (404, missing.content)
        assert _links(api)[-1] == (action, "denied", None)


def test_a_run_does_not_replace_the_identity(api: EvidenceApi) -> None:
    run_id = _start_run(api, PATIENT)
    for url in _reads(api).values():
        assert api.client.get(_in_run(url, run_id)).status_code == 401
    assert _links(api) == []
