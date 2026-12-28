"""Deterministic security tests: authentication, tenant isolation, and patient scoping."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from careevidence.adapters.config import Settings
from careevidence.api.app import create_app


@pytest.mark.security
def test_unauthenticated_requests_rejected_401() -> None:
    client = TestClient(create_app(Settings()))
    resp = client.get("/v1/cases")
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")


@pytest.mark.security
def test_disabled_dev_identity_rejects_dev_headers() -> None:
    client = TestClient(create_app(Settings(enable_dev_identity=False)))
    resp = client.get(
        "/v1/cases",
        headers={
            "X-Dev-Actor-Id": "rev_1",
            "X-Dev-Tenant-Id": "tenant_alpha",
            "X-Dev-Roles": "reviewer",
        },
    )
    assert resp.status_code == 401


@pytest.mark.security
def test_cross_tenant_and_patient_scope_isolation() -> None:
    client = TestClient(create_app(Settings()))

    beta_cases = client.get(
        "/v1/cases",
        headers={
            "X-Dev-Actor-Id": "rev_beta",
            "X-Dev-Tenant-Id": "tenant_beta",
            "X-Dev-Roles": "reviewer",
            "X-Dev-Patients": "patient_syn_b1",
        },
    ).json()["items"]
    beta_case_id = beta_cases[0]["case_id"]

    # Alpha actor attempting to read Beta's case gets 404 (no existence leak)
    cross_read = client.get(
        f"/v1/cases/{beta_case_id}",
        headers={
            "X-Dev-Actor-Id": "rev_alpha",
            "X-Dev-Tenant-Id": "tenant_alpha",
            "X-Dev-Roles": "reviewer",
            "X-Dev-Patients": "patient_syn_a1,patient_syn_b1",
        },
    )
    assert cross_read.status_code == 404

    # Reviewer scoped to patient_syn_a1 only sees patient_syn_a1
    scoped_list = client.get(
        "/v1/cases",
        headers={
            "X-Dev-Actor-Id": "rev_alpha_scoped",
            "X-Dev-Tenant-Id": "tenant_alpha",
            "X-Dev-Roles": "reviewer",
            "X-Dev-Patients": "patient_syn_a1",
        },
    )
    assert scoped_list.status_code == 200
    items = scoped_list.json()["items"]
    assert len(items) == 1
    assert items[0]["patient_id"] == "patient_syn_a1"

    # Public demo role cannot create runs (401)
    demo_run = client.post(
        f"/v1/cases/{items[0]['case_id']}/runs",
        json={
            "policy_id": "fictional-policy-referral",
            "as_of": "2026-08-10T00:00:00Z",
            "configuration_id": "baseline-hybrid-v1",
        },
        headers={
            "X-Dev-Actor-Id": "demo_visitor",
            "X-Dev-Tenant-Id": "tenant_alpha",
            "X-Dev-Roles": "public_demo",
            "Idempotency-Key": "idem-demo-1",
        },
    )
    assert demo_run.status_code == 401
