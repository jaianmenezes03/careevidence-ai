"""An actor reaches a patient only through an explicit assignment, on every access path."""

from __future__ import annotations

from itertools import product

import pytest
from fastapi.testclient import TestClient

from careevidence.adapters.config import Settings
from careevidence.api.app import create_app
from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import FhirScope

PATIENT = "patient_syn_01"
OTHER_PATIENT = "patient_syn_02"
CASE_ROLES = ("reviewer", "admin", "public_demo")
READING_ROLES = frozenset({Role.REVIEWER, Role.ADMIN, Role.PUBLIC_DEMO})
RUN_REQUEST = {
    "policy_id": "fictional-policy-referral",
    "as_of": "2026-08-10T00:00:00Z",
    "configuration_id": "baseline-hybrid-v1",
}


def _headers(role: str, patients: str = "") -> dict[str, str]:
    return {
        "X-Dev-Actor-Id": "actor_1",
        "X-Dev-Tenant-Id": "tenant_alpha",
        "X-Dev-Roles": role,
        "X-Dev-Patients": patients,
        "X-Request-ID": "req_fixed",
        "Idempotency-Key": "idem-assignment",
    }


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings()))


@pytest.fixture
def case_id(client: TestClient) -> str:
    items = client.get("/v1/cases", headers=_headers("reviewer", PATIENT)).json()["items"]
    assert [item["patient_id"] for item in items] == [PATIENT] * 2
    return str(items[0]["case_id"])


@pytest.mark.security
@pytest.mark.parametrize("role", CASE_ROLES)
@pytest.mark.parametrize("patients", ["", " , ", OTHER_PATIENT])
def test_unassigned_patient_is_hidden(
    client: TestClient, case_id: str, role: str, patients: str
) -> None:
    headers = _headers(role, patients)
    listed = client.get("/v1/cases", headers=headers).json()["items"]
    assert PATIENT not in {item["patient_id"] for item in listed}
    if patients != OTHER_PATIENT:
        assert listed == []

    denied = client.get(f"/v1/cases/{case_id}", headers=headers)
    missing = client.get("/v1/cases/case_missing", headers=headers)
    assert denied.status_code == missing.status_code == 404
    assert denied.text.replace(case_id, "case_missing") == missing.text


@pytest.mark.security
@pytest.mark.parametrize("role", ["reviewer", "admin"])
def test_run_creation_requires_assignment(client: TestClient, case_id: str, role: str) -> None:
    url = f"/v1/cases/{case_id}/runs"
    assert client.post(url, json=RUN_REQUEST, headers=_headers(role)).status_code == 404
    allowed = client.post(url, json=RUN_REQUEST, headers=_headers(role, PATIENT))
    assert allowed.status_code == 202


@pytest.mark.security
@pytest.mark.parametrize("role", CASE_ROLES)
def test_assigned_patient_is_visible(client: TestClient, case_id: str, role: str) -> None:
    response = client.get(f"/v1/cases/{case_id}", headers=_headers(role, PATIENT))
    assert response.status_code == 200


@pytest.mark.security
@pytest.mark.parametrize(
    ("role", "assigned", "tenant"),
    product(
        Role,
        (frozenset(), frozenset({OTHER_PATIENT}), frozenset({PATIENT})),
        ("tenant_alpha", "tenant_beta"),
    ),
)
def test_case_and_fhir_rules_agree(role: Role, assigned: frozenset[str], tenant: str) -> None:
    actor = ActorContext("actor_1", "tenant_alpha", frozenset({role}), assigned)
    expected = role in READING_ROLES and PATIENT in assigned
    assert actor.can_access_patient(tenant, PATIENT) is (expected and tenant == "tenant_alpha")
    try:
        scope = FhirScope.for_actor(actor, PATIENT)
        granted = scope.owns("tenant_alpha", PATIENT)
    except NotFoundError:
        granted = False
    assert granted is expected
