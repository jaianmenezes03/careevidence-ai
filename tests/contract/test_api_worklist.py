"""The inbox: one queue for each case, totals and filters inside the scope of the caller."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from careevidence.adapters.config import Settings
from careevidence.adapters.memory import InMemoryCaseRepository, InMemoryRunRepository
from careevidence.api.app import create_app
from careevidence.application.worklist import CaseWork, ListWorklistUseCase, Queue, WorklistQuery
from careevidence.domain.entities import (
    ActorContext,
    CaseRun,
    RequirementStatus,
    Role,
    RunStatus,
    SyntheticCase,
)
from careevidence.ingestion.corpus import load_corpus
from tests.contract.evidence_support import headers

pytestmark = pytest.mark.contract

ALPHA = headers(",".join(f"patient_syn_{n:02d}" for n in range(1, 7)))
T0 = datetime(2026, 3, 1, tzinfo=UTC)
CASE = SyntheticCase("case_1", "tenant_alpha", "patient_1", "req_1", "policy_1", T0)
RUN = CaseRun(
    run_id="run_1",
    case_id="case_1",
    tenant_id="tenant_alpha",
    actor_id="actor_1",
    policy_id="p",
    as_of=T0,
    configuration_id="c",
    status=RunStatus.QUEUED,
    idempotency_key="k",
    request_fingerprint="f",
    created_at=T0 + timedelta(days=1),
)


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings()))


def _start(client: TestClient, case_id: str) -> str:
    body = {"policy_id": "p", "as_of": "2026-08-01T00:00:00Z", "configuration_id": "c"}
    response = client.post(
        f"/v1/cases/{case_id}/runs", json=body, headers={**ALPHA, "Idempotency-Key": case_id}
    )
    assert response.status_code == 202
    return str(response.json()["run_id"])


def _list(client: TestClient, **query: str) -> dict[str, Any]:
    response = client.get("/v1/cases", params=query, headers=ALPHA)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert body["count"] == len(body["items"])
    return body


def test_before_any_run_every_case_needs_one(client: TestClient) -> None:
    body = _list(client)
    assert body["totals"] == {
        "all": 12,
        "needs_run": 12,
        "running": 0,
        "needs_evidence": 0,
        "awaiting_review": 0,
        "closed": 0,
    }
    families = ["device", "imaging", "referral"]
    assert body["policy_families"] == [f"fictional-policy-{name}" for name in families]
    dates = [item["updated_at"] for item in body["items"]]
    assert dates == sorted(dates, reverse=True)
    for item in body["items"]:
        assert item["updated_at"] == item["created_at"]
        for name in ("latest_run_id", "run_status", "requirements", "draft_run_id"):
            assert item[name] is None


def test_a_started_case_changes_queue_and_comes_first(client: TestClient) -> None:
    run_id = _start(client, "case_syn_001")
    body = _list(client)
    first = body["items"][0]
    assert (first["case_id"], first["latest_run_id"]) == ("case_syn_001", run_id)
    assert (first["run_status"], first["draft_run_id"]) == ("QUEUED", None)
    assert first["updated_at"] > first["created_at"]
    assert (body["totals"]["running"], body["totals"]["needs_run"]) == (1, 11)
    assert client.get("/v1/cases/case_syn_001", headers=ALPHA).json() == first


def test_the_queue_filters_items_but_not_totals(client: TestClient) -> None:
    _start(client, "case_syn_001")
    running, waiting = _list(client, queue="running"), _list(client, queue="needs_run")
    assert [item["case_id"] for item in running["items"]] == ["case_syn_001"]
    assert waiting["count"] == 11
    assert running["totals"] == waiting["totals"] == _list(client)["totals"]


def test_the_policy_filters_items_and_totals_but_not_the_families(client: TestClient) -> None:
    body = _list(client, policy_family="fictional-policy-imaging")
    assert {item["policy_family"] for item in body["items"]} == {"fictional-policy-imaging"}
    assert body["totals"]["all"] == body["count"] > 0
    assert len(body["policy_families"]) == 3
    assert _list(client, policy_family="other")["totals"]["all"] == 0


def test_the_documents_are_counted_once_for_each_patient(client: TestClient) -> None:
    counted: dict[str, set[str]] = {}
    for bundle in load_corpus(Path("data/fixtures/h1/fhir")).bundles:
        for resource in bundle.resources:
            if resource["resourceType"] == "DocumentReference" and bundle.patient_id:
                counted.setdefault(bundle.patient_id, set()).add(resource["id"])
    for item in _list(client)["items"]:
        assert item["document_count"] == len(counted[item["patient_id"]]) > 0


def test_every_case_has_the_title_its_request_gives(client: TestClient) -> None:
    titles = {
        resource["identifier"][0]["value"]: resource["code"]["text"]
        for bundle in load_corpus(Path("data/fixtures/h1/fhir")).bundles
        for resource in bundle.resources
        if resource["resourceType"] == "ServiceRequest"
    }
    for item in _list(client)["items"]:
        assert item["request_title"] == titles[item["service_request_ref"]]


def test_an_unknown_queue_is_refused(client: TestClient) -> None:
    assert client.get("/v1/cases", params={"queue": "x"}, headers=ALPHA).status_code == 422


@pytest.mark.security
def test_nothing_of_another_patient_is_counted(client: TestClient) -> None:
    _start(client, "case_syn_001")
    one = headers("patient_syn_02,patient_syn_07")
    body = client.get("/v1/cases", headers=one).json()
    assert {item["patient_id"] for item in body["items"]} == {"patient_syn_02"}
    assert (body["totals"]["all"], body["totals"]["running"]) == (2, 0)
    assert body["policy_families"] == ["fictional-policy-imaging"]
    hidden = client.get("/v1/cases/case_syn_001", headers=one)
    missing = client.get("/v1/cases/missing", headers=one)
    assert (hidden.status_code, hidden.content) == (404, missing.content)


@pytest.mark.parametrize(
    ("status", "queue"),
    [
        (None, Queue.NEEDS_RUN),
        (RunStatus.FAILED, Queue.NEEDS_RUN),
        (RunStatus.CANCELLED, Queue.NEEDS_RUN),
        (RunStatus.QUEUED, Queue.RUNNING),
        (RunStatus.RUNNING, Queue.RUNNING),
        (RunStatus.AWAITING_REVIEW, Queue.AWAITING_REVIEW),
        (RunStatus.FINALIZED, Queue.CLOSED),
        (RunStatus.REJECTED, Queue.CLOSED),
    ],
)
def test_every_status_has_one_queue(status: RunStatus | None, queue: Queue) -> None:
    run = None if status is None else replace(RUN, status=status)
    assert CaseWork(CASE, run).queue is queue


def test_only_a_review_with_something_lacking_needs_evidence() -> None:
    waiting = replace(RUN, status=RunStatus.AWAITING_REVIEW)
    for status in RequirementStatus:
        lacking = status in {RequirementStatus.MISSING, RequirementStatus.CONTRADICTORY}
        expected = Queue.NEEDS_EVIDENCE if lacking else Queue.AWAITING_REVIEW
        assert CaseWork(CASE, waiting, requirements={status: 1}).queue is expected
    closed = replace(RUN, status=RunStatus.FINALIZED)
    counts = {RequirementStatus.MISSING: 1}
    assert CaseWork(CASE, closed, requirements=counts).queue is Queue.CLOSED


def test_the_latest_run_and_the_latest_draft_can_differ() -> None:
    runs = InMemoryRunRepository()
    later = RUN.created_at + timedelta(days=1)
    # Saved out of order, and one of them belongs to another tenant.
    runs.save(replace(RUN, run_id="run_3", idempotency_key="3", created_at=later))
    runs.save(replace(RUN, run_id="run_2", idempotency_key="2", draft_revision=1))
    runs.save(
        replace(RUN, run_id="run_9", tenant_id="tenant_beta", created_at=later + timedelta(days=1))
    )
    actor = ActorContext(
        "actor_1", "tenant_alpha", frozenset({Role.REVIEWER}), frozenset({"patient_1"})
    )
    use_case = ListWorklistUseCase(InMemoryCaseRepository([CASE]), runs)
    (work,) = use_case.execute(actor, WorklistQuery()).items
    assert work.latest_run is not None
    assert work.draft_run is not None
    assert (work.latest_run.run_id, work.draft_run.run_id) == ("run_3", "run_2")
    assert work.updated_at == later
