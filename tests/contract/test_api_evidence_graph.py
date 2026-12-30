"""The graph of a run: real records and links, whole or not at all."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from careevidence.agents.graph import run_graph
from careevidence.agents.graph.derive import derive_case_graph
from tests.contract.evidence_support import RECORDS, SCOPE, EvidenceApi, headers, open_api

pytestmark = pytest.mark.contract

CASE, REQUEST = "case_syn_003", "req_syn_003"
AS_OF = datetime(2026, 7, 1, tzinfo=UTC)
CONTEXT = RECORDS.get_patient_context(SCOPE, REQUEST, AS_OF)


@pytest.fixture
def api(tmp_path: Path) -> Iterator[EvidenceApi]:
    opened = open_api(tmp_path)
    yield opened
    opened.engine.dispose()


def _start_run(api: EvidenceApi, as_of: datetime = AS_OF) -> str:
    body = {"policy_id": "p", "as_of": as_of.isoformat(), "configuration_id": "c"}
    response = api.client.post(
        f"/v1/cases/{CASE}/runs",
        json=body,
        headers={**headers(), "Idempotency-Key": "graph-1"},
    )
    assert response.status_code == 202
    return f"/v1/runs/{response.json()['run_id']}/evidence-graph"


def test_the_graph_has_every_record_and_every_link(api: EvidenceApi) -> None:
    url = _start_run(api)
    response = api.client.get(url, headers=headers())
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert body["draft_revision"] == 0
    assert datetime.fromisoformat(body["as_of"]) == AS_OF

    nodes = {node["node_id"]: node for node in body["nodes"]}
    assert len(nodes) == len(body["nodes"])
    held = {n["reference"]: n for n in body["nodes"] if n["kind"] == "source" and n["in_case"]}
    views = (CONTEXT.request, *CONTEXT.resources, *CONTEXT.documents)
    assert held.keys() == {str(view.pointer.reference) for view in views}
    for view in views:
        node = held[str(view.pointer.reference)]
        assert node["version"] == view.pointer.reference.version
        assert datetime.fromisoformat(node["recorded_at"]) == view.pointer.recorded_at
        assert node["title"] == dict(view.attributes).get("name")

    links = {
        (nodes[e["from"]]["reference"], e["relation"], nodes[e["to"]]["reference"].split("/_")[0])
        for e in body["edges"]
    }
    expected = derive_case_graph(CONTEXT).edges
    assert links == {
        (str(e.source.reference), e.kind.value, str(e.target.unversioned())) for e in expected
    }
    assert len({e["edge_id"] for e in body["edges"]}) == len(body["edges"]) == len(expected)
    assert api.audit() == [("tenant_alpha", "case_graph.read", url.split("/")[3], "allowed")]


def test_before_the_draft_there_are_no_requirements_or_citations(api: EvidenceApi) -> None:
    body = api.client.get(_start_run(api), headers=headers()).json()
    assert {node["kind"] for node in body["nodes"]} == {"request", "source"}
    assert {edge["kind"] for edge in body["edges"]} == {"linked_to"}
    (request,) = [node for node in body["nodes"] if node["kind"] == "request"]
    assert request["reference"] == str(CONTEXT.request.pointer.reference)


def test_a_record_outside_the_case_is_named_without_facts(api: EvidenceApi) -> None:
    body = api.client.get(_start_run(api), headers=headers()).json()
    outside = [n for n in body["nodes"] if n["kind"] == "source" and not n["in_case"]]
    assert outside
    facts = ("title", "version", "recorded_at", "effective_at")
    assert all(node[name] is None for node in outside for name in facts)


def test_a_graph_over_the_limit_is_an_error(
    api: EvidenceApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = _start_run(api)
    size = len(api.client.get(url, headers=headers()).json()["nodes"]) - 1  # without the request
    monkeypatch.setattr(run_graph, "MAX_NODES", size)
    assert api.client.get(url, headers=headers()).status_code == 200
    monkeypatch.setattr(run_graph, "MAX_NODES", size - 1)
    response = api.client.get(url, headers=headers())
    assert response.status_code == 400
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"].endswith("traversal_limit")


def test_every_case_of_the_api_has_a_graph(api: EvidenceApi) -> None:
    late = datetime(2027, 1, 1, tzinfo=UTC)
    seen = 0
    for tenant, numbers in (("tenant_alpha", range(1, 7)), ("tenant_beta", range(7, 13))):
        identity = headers(",".join(f"patient_syn_{n:02d}" for n in numbers), tenant=tenant)
        for case in api.client.get("/v1/cases", headers=identity).json()["items"]:
            run = api.client.post(
                f"/v1/cases/{case['case_id']}/runs",
                json={"policy_id": "p", "as_of": late.isoformat(), "configuration_id": "c"},
                headers={**identity, "Idempotency-Key": "every"},
            ).json()["run_id"]
            graph = api.client.get(f"/v1/runs/{run}/evidence-graph", headers=identity)
            assert graph.status_code == 200
            seen += 1
    assert seen == 24


def test_a_run_without_its_request_is_never_an_empty_graph(api: EvidenceApi) -> None:
    before = datetime(2020, 1, 1, tzinfo=UTC)
    response = api.client.get(_start_run(api, before), headers=headers())
    assert response.status_code == 502
    assert [row[3] for row in api.audit()] == ["invalid"]


@pytest.mark.security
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
def test_a_run_out_of_scope_is_like_a_missing_run(
    api: EvidenceApi, identity: dict[str, str]
) -> None:
    denied = api.client.get(_start_run(api), headers=identity)
    absent = api.client.get("/v1/runs/missing/evidence-graph", headers=headers())
    assert (denied.status_code, denied.content) == (404, absent.content)


@pytest.mark.security
def test_the_graph_needs_an_identity(api: EvidenceApi) -> None:
    assert api.client.get(_start_run(api)).status_code == 401


def test_the_contract_names_both_ends_of_a_link(api: EvidenceApi) -> None:
    spec: dict[str, Any] = api.client.get("/openapi.json").json()
    edge = spec["components"]["schemas"]["LinkedToEdgeDTO"]
    assert {"edge_id", "from", "to", "relation"} <= edge["properties"].keys()
