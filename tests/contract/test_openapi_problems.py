"""OpenAPI declares the errors and the identity that the /v1 routes really use."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from careevidence.adapters.config import Settings
from careevidence.api.app import create_app
from tests.contract.evidence_support import open_api

pytestmark = pytest.mark.contract

PROBLEM = "application/problem+json"
IDENTITY = {
    "X-Dev-Actor-Id": "rev_alpha_1",
    "X-Dev-Tenant-Id": "tenant_alpha",
    "X-Dev-Roles": "reviewer",
    "X-Dev-Patients": "patient_syn_01,patient_syn_02",
}
RUN = {"policy_id": "p", "as_of": "2026-08-10T00:00:00Z", "configuration_id": "c"}
# The reads of the evidence viewer, which need a store. They have a test of their own.
READS = {
    ("get", "/v1/documents/{document_id}/versions"): {"401", "404", "502"},
    ("get", "/v1/cases/{case_id}/evidence"): {"401", "404", "502"},
    ("get", "/v1/evidence/{evidence_id}"): {"401", "404", "502"},
    ("get", "/v1/documents/{document_id}/versions/{version_id}/content"): {"401", "404", "502"},
}
# Its errors are in test_api_document_versions.py.
VERSIONS = {("get", "/v1/documents/{document_id}/comparison"): {"400", "401", "404", "502"}}
# Its errors are in test_api_evidence_graph.py.
GRAPH = {("get", "/v1/runs/{run_id}/evidence-graph"): {"400", "401", "404", "502"}}
# Its errors are in test_api_recorded_retrieval.py.
SANDBOX = {
    ("get", "/v1/sandbox/retrieval"): {"401", "502"},
    ("get", "/v1/sandbox/retrieval/result"): {"401", "404", "502"},
}
# Their errors are in test_api_run_governance.py.
GOVERNANCE = {
    ("get", "/v1/runs/{run_id}/permissions"): {"401", "404"},
    ("get", "/v1/runs/{run_id}/audit-events"): {"401", "404", "422", "502"},
}
# Its errors are in test_api_run_options.py.
OPTIONS = {("get", "/v1/cases/{case_id}/run-options"): {"401", "404", "502"}}
EXPECTED = {
    ("get", "/v1/cases"): {"401", "422"},
    ("get", "/v1/cases/{case_id}"): {"401", "404"},
    ("post", "/v1/cases/{case_id}/runs"): {"401", "404", "409", "422"},
}


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(Settings()))


@pytest.fixture(scope="module")
def spec(client: TestClient) -> dict[str, Any]:
    document: dict[str, Any] = client.get("/openapi.json").json()
    return document


def _operations(spec: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(m, p): op for p, item in spec["paths"].items() for m, op in item.items()}


def _assert_matches(spec: dict[str, Any], schema: dict[str, Any], body: object) -> None:
    validator = Draft202012Validator({**schema, "components": spec["components"]})
    assert [e.message for e in validator.iter_errors(body)] == []


def test_every_v1_route_declares_its_problem_responses(spec: dict[str, Any]) -> None:
    declared = {
        key: {s for s, r in op["responses"].items() if PROBLEM in r.get("content", {})}
        for key, op in _operations(spec).items()
        if key[1].startswith("/v1/")
    }
    # A token needs the keys of the issuer, so every route can answer 502.
    documented = EXPECTED | READS | GRAPH | SANDBOX | VERSIONS | GOVERNANCE | OPTIONS
    assert declared == {key: statuses | {"502"} for key, statuses in documented.items()}


def test_real_errors_match_the_declared_schema(client: TestClient, spec: dict[str, Any]) -> None:
    case_id = client.get("/v1/cases", headers=IDENTITY).json()["items"][0]["case_id"]
    keyed = {**IDENTITY, "Idempotency-Key": "openapi-1"}
    runs = "/v1/cases/{case_id}/runs"
    assert client.post(f"/v1/cases/{case_id}/runs", json=RUN, headers=keyed).status_code == 202
    calls: list[tuple[str, str, str, dict[str, str], object, str]] = [
        ("get", "/v1/cases", case_id, {}, None, "401"),
        ("get", "/v1/cases", case_id, IDENTITY, None, "422"),
        ("get", "/v1/cases/{case_id}", case_id, {}, None, "401"),
        ("get", "/v1/cases/{case_id}", "missing", IDENTITY, None, "404"),
        ("post", runs, case_id, {}, RUN, "401"),
        ("post", runs, "missing", keyed, RUN, "404"),
        ("post", runs, case_id, keyed, {**RUN, "policy_id": "other"}, "409"),
        ("post", runs, case_id, IDENTITY, RUN, "422"),
    ]
    for method, path, target, headers, body, status in calls:
        url = path.format(case_id=target)
        query = {"after": "x"} if (method, status) == ("get", "422") else None
        response = client.request(method, url, params=query, headers=headers, json=body)
        assert (path, str(response.status_code)) == (path, status)
        assert response.headers["content-type"] == PROBLEM
        declared = _operations(spec)[method, path]["responses"][status]["content"][PROBLEM]
        _assert_matches(spec, declared["schema"], response.json())
        assert response.json()["status"] == response.status_code
    assert {(c[0], c[1], c[5]) for c in calls} == {
        (method, path, status) for (method, path), codes in EXPECTED.items() for status in codes
    }


def test_real_errors_of_the_reads_match_the_declared_schema(
    client: TestClient, spec: dict[str, Any], tmp_path: Path
) -> None:
    """Without a configured store the default application answers 502."""
    stored = open_api(tmp_path)
    visible = client.get("/v1/cases", headers=IDENTITY).json()["items"][0]["case_id"]
    answers = {"401": (client, {}), "404": (stored.client, IDENTITY), "502": (client, IDENTITY)}
    for (method, path), statuses in READS.items():
        assert statuses == answers.keys()
        for status, (caller, headers) in answers.items():
            case_id = "missing" if status == "404" else visible
            url = path.format(
                case_id=case_id, evidence_id="any", document_id="any", version_id="any"
            )
            response = caller.request(method, url, headers=headers)
            assert (path, str(response.status_code)) == (path, status)
            assert response.headers["content-type"] == PROBLEM
            declared = _operations(spec)[method, path]["responses"][status]["content"][PROBLEM]
            _assert_matches(spec, declared["schema"], response.json())
    stored.engine.dispose()


def test_malformed_body_keeps_its_own_422_shape(client: TestClient, spec: dict[str, Any]) -> None:
    path = "/v1/cases/{case_id}/runs"
    response = client.post(path.format(case_id="any"), json={}, headers=IDENTITY)
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/json"
    declared = _operations(spec)["post", path]["responses"]["422"]["content"]["application/json"]
    _assert_matches(spec, declared["schema"], response.json())


def test_development_identity_is_the_declared_security(
    client: TestClient, spec: dict[str, Any]
) -> None:
    schemes = dict(spec["components"]["securitySchemes"])
    login = schemes.pop("Login")
    assert (login["type"], login["scheme"], login["bearerFormat"]) == ("http", "bearer", "JWT")
    assert {(s["type"], s["in"], s["name"]) for s in schemes.values()} == {
        ("apiKey", "header", name) for name in IDENTITY
    }
    assert all("development" in s["description"].lower() for s in schemes.values())
    for (_, path), operation in _operations(spec).items():
        if not path.startswith("/v1/"):
            assert "security" not in operation
            continue
        # The login itself is tested in tests/security/test_oidc_tokens.py.
        assert operation["security"][0] == {"Login": []}
        for alternative in operation["security"][1:]:
            names = [schemes[scheme]["name"] for scheme in alternative]
            headers = {name: IDENTITY[name] for name in names}
            assert client.get("/v1/cases", headers=headers).status_code == 200
            for name in headers.keys() - {"X-Dev-Patients"}:
                fewer = {k: v for k, v in headers.items() if k != name}
                assert client.get("/v1/cases", headers=fewer).status_code == 401
