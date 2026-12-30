"""Contract tests for the H0 FastAPI vertical slice and OpenAPI schema."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from careevidence.adapters.config import Settings
from careevidence.adapters.memory import StaticHealthProbe
from careevidence.api.app import create_app
from careevidence.application.health import CheckHealthUseCase


def _alpha_headers(patients: str = "patient_syn_01,patient_syn_02") -> dict[str, str]:
    headers = {
        "X-Dev-Actor-Id": "rev_alpha_1",
        "X-Dev-Tenant-Id": "tenant_alpha",
        "X-Dev-Roles": "reviewer",
    }
    if patients:
        headers["X-Dev-Patients"] = patients
    return headers


@pytest.mark.contract
def test_healthz_and_readyz_and_correlation_id() -> None:
    app = create_app(Settings())
    client = TestClient(app)

    live = client.get("/healthz", headers={"X-Request-ID": "req_custom_123"})
    assert live.status_code == 200
    assert live.json() == {"status": "ok"}
    assert live.headers["X-Request-ID"] == "req_custom_123"

    ready = client.get("/readyz")
    assert ready.status_code == 200
    body = ready.json()
    assert body["status"] == "ready"
    assert body["profile"] == "test"
    assert body["checks"] == {"config": True, "synthetic_fixture": True}

    # Degraded readiness returns 503
    app.state.check_health_use_case = CheckHealthUseCase(
        profile="test",
        probes=[StaticHealthProbe(name="db", ready=False)],
    )
    degraded = client.get("/readyz")
    assert degraded.status_code == 503
    assert degraded.json()["status"] == "degraded"


@pytest.mark.contract
def test_a_chosen_projection_that_is_down_makes_the_api_not_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    down = StaticHealthProbe(name="projection", ready=False)
    monkeypatch.setattr("careevidence.api.app.projection_probes", lambda _settings: [down])

    ready = TestClient(create_app(Settings())).get("/readyz")

    assert ready.status_code == 503
    assert ready.json()["checks"] == {
        "config": True,
        "synthetic_fixture": True,
        "projection": False,
    }


@pytest.mark.contract
def test_cases_and_idempotent_run_creation_vertical_slice() -> None:
    client = TestClient(create_app(Settings()))

    listed = client.get("/v1/cases", headers=_alpha_headers())
    assert listed.status_code == 200
    data = listed.json()
    assert data["count"] == 4
    case_id = data["items"][0]["case_id"]

    fetched = client.get(f"/v1/cases/{case_id}", headers=_alpha_headers())
    assert fetched.status_code == 200
    assert fetched.json()["case_id"] == case_id

    payload = {
        "policy_id": "fictional-policy-referral",
        "as_of": "2026-08-10T00:00:00Z",
        "configuration_id": "baseline-hybrid-v1",
    }
    headers = {**_alpha_headers(), "Idempotency-Key": "idem-001"}
    created = client.post(f"/v1/cases/{case_id}/runs", json=payload, headers=headers)
    assert created.status_code == 202
    first_run = created.json()
    assert first_run["status"] == "QUEUED"
    assert first_run["case_id"] == case_id

    # Same Idempotency-Key + same payload returns identical run_id
    replayed = client.post(f"/v1/cases/{case_id}/runs", json=payload, headers=headers)
    assert replayed.status_code == 202
    assert replayed.json()["run_id"] == first_run["run_id"]

    # Same Idempotency-Key + different payload returns 409 RFC 9457 Problem Details
    conflict = client.post(
        f"/v1/cases/{case_id}/runs",
        json={**payload, "configuration_id": "different-config"},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.headers["content-type"].startswith("application/problem+json")
    assert conflict.json()["status"] == 409


@pytest.mark.contract
def test_openapi_schema_exposes_h0_routes() -> None:
    app = create_app(Settings())
    schema = app.openapi()
    assert "/healthz" in schema["paths"]
    assert "/readyz" in schema["paths"]
    assert "/v1/cases" in schema["paths"]
    assert "/v1/cases/{case_id}" in schema["paths"]
    assert "/v1/cases/{case_id}/runs" in schema["paths"]
