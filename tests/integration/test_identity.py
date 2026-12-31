"""The login on a real Keycloak, from its form to an answer of the API.

Run it with ``uv run poe identity-up`` and ``uv run poe test-identity``. An unreachable server is
a failure.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import secrets
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from careevidence.adapters.config import ExecutionProfile, Settings
from careevidence.api.app import create_app

pytestmark = pytest.mark.integration

ISSUER = "http://127.0.0.1:8180/realms/careevidence"
OIDC = f"{ISSUER}/protocol/openid-connect"
CALLBACK = "http://127.0.0.1:5173/auth/callback"
PASSWORD = "careevidence_user_local_dev_only"  # from compose.yaml, only for the local container


@pytest.fixture(scope="module")
def client() -> TestClient:
    settings = Settings(
        profile=ExecutionProfile.DEMO_FULL,
        enable_dev_identity=False,
        oidc_issuer=ISSUER,
        oidc_jwks_url=f"{OIDC}/certs",
    )
    return TestClient(create_app(settings))


def _authorize(**changes: str) -> httpx.Response:
    query = {
        "client_id": "careevidence-web",
        "response_type": "code",
        "scope": "openid",
        "redirect_uri": CALLBACK,
        "state": "state_1",
        **changes,
    }
    return httpx.get(f"{OIDC}/auth", params=query, timeout=30)


def _challenge(verifier: str) -> dict[str, str]:
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return {"code_challenge": challenge, "code_challenge_method": "S256"}


def _sign_in(username: str) -> dict[str, Any]:
    """Do what a browser does, and return the tokens."""
    verifier = secrets.token_urlsafe(48)
    page = _authorize(**_challenge(verifier))
    assert page.status_code == 200, page.text[:500]
    form = re.search(r'<form[^>]*action="([^"]+)"', page.text)
    assert form is not None
    # Sent by hand: a browser accepts Secure cookies from 127.0.0.1, and httpx does not.
    cookies = "; ".join(c.split(";")[0] for c in page.headers.get_list("set-cookie"))
    answer = httpx.post(
        html.unescape(form.group(1)),
        data={"username": username, "password": PASSWORD},
        headers={"Cookie": cookies},
        timeout=30,
    )
    assert answer.status_code == 302, answer.text[:500]
    location = answer.headers["location"]
    assert location.startswith(f"{CALLBACK}?")
    (code,) = parse_qs(urlsplit(location).query)["code"]
    tokens = httpx.post(
        f"{OIDC}/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "careevidence-web",
            "redirect_uri": CALLBACK,
            "code": code,
            "code_verifier": verifier,
        },
        timeout=30,
    )
    assert tokens.status_code == 200, tokens.text
    body: dict[str, Any] = tokens.json()
    return body


def _cases(client: TestClient, token: str) -> httpx.Response:
    response: httpx.Response = client.get("/v1/cases", headers={"Authorization": f"Bearer {token}"})
    return response


@pytest.mark.parametrize(
    ("username", "tenant", "patients"),
    [
        ("reviewer-alpha", "tenant_alpha", range(1, 7)),
        ("reviewer-beta", "tenant_beta", range(7, 13)),
        ("demo-alpha", "tenant_alpha", range(1, 2)),
    ],
)
def test_each_person_sees_only_the_assigned_patients(
    client: TestClient, username: str, tenant: str, patients: range
) -> None:
    response = _cases(client, _sign_in(username)["access_token"])
    assert response.status_code == 200
    found = {(c["tenant_id"], c["patient_id"]) for c in response.json()["items"]}
    assert found == {(tenant, f"patient_syn_{number:02d}") for number in patients}


def test_the_roles_of_the_issuer_are_the_ones_the_api_uses(client: TestClient) -> None:
    codes = {}
    for username in ("reviewer-alpha", "demo-alpha"):
        token = _sign_in(username)["access_token"]
        case_id = _cases(client, token).json()["items"][0]["case_id"]
        response = client.post(
            f"/v1/cases/{case_id}/runs",
            json={"policy_id": "p", "as_of": "2026-08-01T00:00:00Z", "configuration_id": "c"},
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": username},
        )
        codes[username] = response.status_code
    assert codes == {"reviewer-alpha": 202, "demo-alpha": 401}


def test_the_id_token_is_not_a_login_and_has_no_scope(client: TestClient) -> None:
    id_token = _sign_in("reviewer-alpha")["id_token"]
    assert _cases(client, id_token).status_code == 401
    payload = id_token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    assert not any(name.startswith("careevidence_") for name in claims)


def test_a_login_without_pkce_or_with_only_a_password_is_refused() -> None:
    without = _authorize()
    assert "code=" not in without.headers.get("location", "")
    assert without.status_code != 200
    password = httpx.post(
        f"{OIDC}/token",
        data={
            "grant_type": "password",
            "client_id": "careevidence-web",
            "username": "reviewer-alpha",
            "password": PASSWORD,
        },
        timeout=30,
    )
    assert password.status_code in {400, 401}


def test_the_api_is_ready_with_the_keys_of_the_issuer(client: TestClient) -> None:
    response = client.get("/readyz")
    assert (response.status_code, response.json()["checks"]["identity"]) == (200, True)
