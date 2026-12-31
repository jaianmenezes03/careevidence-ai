"""What a run may do and who read what in it, for whoever may open the run."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from careevidence.adapters.audit import SqlAuditLog
from careevidence.adapters.config import Settings
from careevidence.adapters.db import audit_event_table
from careevidence.adapters.memory import InMemoryCaseRepository, InMemoryRunRepository, SystemClock
from careevidence.agents.policy.permissions import (
    CASE_TOOLS,
    NOT_REGISTERED,
    ReadRunPermissionsUseCase,
    ToolDenial,
)
from careevidence.agents.tools.case_tools import build_case_tools
from careevidence.api.app import create_app
from careevidence.application.cases import GetRunUseCase
from careevidence.domain.audit import AuditAction, AuditEvent, AuditOutcome
from careevidence.domain.entities import ActorContext, CaseRun, Role, RunStatus, SyntheticCase
from tests.contract.evidence_support import PATIENT, EvidenceApi, headers, open_api

pytestmark = pytest.mark.contract

START = datetime(2026, 7, 1, tzinfo=UTC)
EVENTS = datetime(2026, 1, 1, tzinfo=UTC)  # before the fixed clock of the API
MISSING = "run_syn_000000000000"


@pytest.fixture
def api(tmp_path: Path) -> Iterator[EvidenceApi]:
    opened = open_api(tmp_path)
    yield opened
    opened.engine.dispose()


def _start_run(client: TestClient, patient: str = PATIENT, key: str = "run-1") -> dict[str, Any]:
    who = headers(patient)
    case_id = client.get("/v1/cases", headers=who).json()["items"][0]["case_id"]
    response = client.post(
        f"/v1/cases/{case_id}/runs",
        json={"policy_id": "p", "as_of": START.isoformat(), "configuration_id": "c"},
        headers={**who, "Idempotency-Key": key},
    )
    assert response.status_code == 202
    body: dict[str, Any] = response.json()
    return body


def _event(number: int, run_id: str | None, **changes: Any) -> AuditEvent:
    """Two events share each moment, so only the ID can separate them."""
    event = AuditEvent(
        audit_id=f"aud_{number:032x}",
        tenant_id="tenant_alpha",
        actor_id="actor_1",
        action=AuditAction.READ_EVIDENCE,
        resource_ref=f"ev_{number}",
        outcome=AuditOutcome.ALLOWED,
        correlation_id=f"req_{number}",
        created_at=EVENTS + timedelta(seconds=number // 2),
        run_id=run_id,
    )
    return replace(event, **changes)


def _pages(api: EvidenceApi, run_id: str, **query: str) -> list[list[dict[str, Any]]]:
    url, pages = f"/v1/runs/{run_id}/audit-events", []
    while True:
        response = api.client.get(url, params=query, headers=headers())
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        body = response.json()
        assert body["run_id"] == run_id
        pages.append(body["items"])
        if body["next_after"] is None:
            return pages
        query["after"] = body["next_after"]


def test_the_permissions_are_those_of_the_real_tools() -> None:
    client = TestClient(create_app(Settings()))
    run = _start_run(client)
    response = client.get(f"/v1/runs/{run['run_id']}/permissions", headers=headers())
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert (body["run_id"], body["case_id"]) == (run["run_id"], run["case_id"])
    assert body["roles"] == ["reviewer"]
    assert datetime.fromisoformat(body["observed_at"]).utcoffset() is not None
    states = {tool["name"]: (tool["state"], tool["denied_reason"]) for tool in body["tools"]}
    assert states == {
        "get_patient_context": ("allowed", None),
        "get_policy_requirements": ("allowed", None),
        "get_case_graph": ("allowed", None),
        "get_aggregate_metrics": ("denied", "not_registered"),
    }
    for tool, definition in zip(body["tools"], (*CASE_TOOLS, *NOT_REGISTERED), strict=True):
        assert (tool["version"], tool["access"]) == (definition.version, "read")
        assert tool["definition_sha256"] == definition.sha256
        assert tool["limits"]["records"] == definition.limits.records
    assert body["human_only"] == ["ACCEPT_DRAFT", "REQUEST_CORRECTION", "REJECT_DRAFT"]
    assert "bypass_human_review" in body["always_blocked"]
    assert not set(body["human_only"]) & set(body["always_blocked"])


def test_the_listed_tools_are_the_ones_a_server_registers() -> None:
    source = cast(Any, None)  # only the definitions are read
    registered = build_case_tools(source, source, source)
    assert tuple(tool.definition for tool in registered) == CASE_TOOLS


def test_a_tool_that_the_role_may_not_use_is_denied() -> None:
    case = SyntheticCase("case_1", "tenant_alpha", PATIENT, "req_1", "p", START)
    run = CaseRun(
        run_id="run_1",
        case_id="case_1",
        tenant_id="tenant_alpha",
        actor_id="actor_1",
        policy_id="p",
        as_of=START,
        configuration_id="c",
        status=RunStatus.QUEUED,
        idempotency_key="k",
        request_fingerprint="f",
        created_at=START,
    )
    runs = InMemoryRunRepository()
    runs.save(run)
    first, *others = CASE_TOOLS
    tools = (replace(first, roles=frozenset({Role.ADMIN})), *others)
    use_case = ReadRunPermissionsUseCase(
        GetRunUseCase(InMemoryCaseRepository([case]), runs), SystemClock(), tools
    )
    actor = ActorContext(
        "actor_1", "tenant_alpha", frozenset({Role.REVIEWER}), frozenset({PATIENT})
    )
    found = use_case.execute(actor, "run_1").tools
    assert [tool.denied for tool in found] == [
        ToolDenial.ROLE,
        None,
        None,
        ToolDenial.NOT_REGISTERED,
    ]


@pytest.mark.parametrize("limit", ["1", "3", "7"])
def test_the_pages_give_each_event_of_the_run_once_and_newest_first(
    api: EvidenceApi, limit: str
) -> None:
    """The reads of the list are recorded while it is read, and they never move a page."""
    run_id = _start_run(api.client)["run_id"]
    log = SqlAuditLog(api.engine)
    for number in range(7):
        log.record(_event(number, run_id))
    log.record(_event(7, None))
    log.record(_event(8, "run_other"))
    log.record(_event(9, run_id, tenant_id="tenant_beta"))
    pages = _pages(api, run_id, limit=limit)
    assert [e["resource_ref"] for page in pages for e in page] == [
        f"ev_{number}" for number in reversed(range(7))
    ]
    assert all(len(page) == int(limit) for page in pages[:-1])
    assert pages[0][0] == {
        "audit_id": f"aud_{6:032x}",
        "created_at": "2026-01-01T00:00:03Z",
        "actor_id": "actor_1",
        "action": "evidence.read",
        "resource_ref": "ev_6",
        "outcome": "allowed",
        "reason": None,
        "correlation_id": "req_6",
    }


def test_the_filters_apply_before_the_pages(api: EvidenceApi) -> None:
    run_id = _start_run(api.client)["run_id"]
    log = SqlAuditLog(api.engine)
    for number in range(8):
        log.record(
            _event(
                number,
                run_id,
                action=AuditAction.READ_DOCUMENT if number % 2 else AuditAction.READ_EVIDENCE,
                outcome=AuditOutcome.DENIED if number < 4 else AuditOutcome.ALLOWED,
            )
        )
    query = {"action": "document.read_content", "outcome": "denied", "limit": "1"}
    pages = _pages(api, run_id, **query)
    assert [[e["resource_ref"] for e in page] for page in pages] == [["ev_3"], ["ev_1"]]
    assert _pages(api, run_id, action="not.an_action") == [[]]


def test_reading_the_audit_is_in_the_audit_of_the_run(api: EvidenceApi) -> None:
    run_id = _start_run(api.client)["run_id"]
    assert _pages(api, run_id) == [[]]
    ((event,),) = _pages(api, run_id)
    assert (event["action"], event["resource_ref"], event["outcome"]) == (
        "run_audit.read",
        run_id,
        "allowed",
    )


def test_a_citation_opened_from_the_run_appears(api: EvidenceApi) -> None:
    run_id = _start_run(api.client)["run_id"]
    url = f"{api.evidence_url}?run_id={run_id}"
    assert api.client.get(url, headers=headers()).status_code == 200
    ((event,),) = _pages(api, run_id)
    assert (event["action"], event["resource_ref"]) == ("evidence.read", api.cell.evidence_id)


def test_a_stored_event_that_cannot_be_read_stops_the_list(api: EvidenceApi) -> None:
    run_id = _start_run(api.client)["run_id"]
    SqlAuditLog(api.engine).record(_event(1, run_id))
    with api.engine.begin() as connection:
        connection.execute(update(audit_event_table).values(outcome="other"))
    response = api.client.get(f"/v1/runs/{run_id}/audit-events", headers=headers())
    assert response.status_code == 502


def _cursor(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "query",
    [
        {"after": "x"},
        {"after": _cursor('["audit","2026-07-01T00:00:00","aud_' + "0" * 32 + '"]')},
        {"after": _cursor('["audit","2026-07-01T00:00:00+00:00","aud_1"]')},
        {"after": _cursor('["audit","2026-07-01T00:00:00+00:00",7]')},
        {"after": _cursor('["other","2026-07-01T00:00:00+00:00","aud_' + "0" * 32 + '"]')},
        {"after": _cursor('["updated_at",true,"2026-07-01T00:00:00+00:00","case_1"]')},
        {"limit": "0"},
        {"limit": "201"},
        {"outcome": "other"},
        {"action": "a sentence"},
    ],
)
def test_a_query_that_makes_no_sense_is_refused(api: EvidenceApi, query: dict[str, str]) -> None:
    run_id = _start_run(api.client)["run_id"]
    url = f"/v1/runs/{run_id}/audit-events"
    assert api.client.get(url, params=query, headers=headers()).status_code == 422


@pytest.mark.security
@pytest.mark.parametrize("read", ["permissions", "audit-events"])
@pytest.mark.parametrize(
    "identity",
    [
        headers(tenant="tenant_beta"),
        headers("patient_syn_01"),
        headers(""),
        headers(role="ingestion_operator"),
    ],
    ids=["tenant", "patient", "empty", "role"],
)
def test_a_run_of_someone_else_is_like_a_missing_one(
    api: EvidenceApi, read: str, identity: dict[str, str]
) -> None:
    run_id = _start_run(api.client)["run_id"]
    denied = api.client.get(f"/v1/runs/{run_id}/{read}", headers=identity)
    absent = api.client.get(f"/v1/runs/{MISSING}/{read}", headers=headers())
    assert (denied.status_code, denied.content) == (404, absent.content)
    assert api.client.get(f"/v1/runs/{run_id}/{read}").status_code == 401


def test_the_audit_needs_a_store_and_the_permissions_do_not() -> None:
    client = TestClient(create_app(Settings(object_store_access_key=None)))
    run_id = _start_run(client)["run_id"]
    assert client.get(f"/v1/runs/{run_id}/permissions", headers=headers()).status_code == 200
    assert client.get(f"/v1/runs/{run_id}/audit-events", headers=headers()).status_code == 502
