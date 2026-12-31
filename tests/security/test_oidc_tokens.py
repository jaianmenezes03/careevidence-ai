"""Login with OIDC: only a token signed by the issuer, for this API and still in force."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from functools import cache
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from careevidence.adapters.config import Environment, ExecutionProfile, Settings
from careevidence.adapters.signing_keys import HttpSigningKeys
from careevidence.api.app import create_app
from careevidence.domain.errors import UpstreamUnavailableError

pytestmark = pytest.mark.security

ISSUER = "http://127.0.0.1:8180/realms/careevidence"
KEYS_URL = f"{ISSUER}/protocol/openid-connect/certs"
AUDIENCE = "careevidence-api"
SUBJECT = "0f8fad5b-d9cb-469f-a165-70867728950e"
LOGIN = Settings(enable_dev_identity=False, oidc_issuer=ISSUER, oidc_jwks_url=KEYS_URL)


@cache
def private_key(name: str = "issuer", bits: int = 2048) -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=bits)


def published(
    key_id: str = "k1", key: rsa.RSAPrivateKey | None = None, **more: Any
) -> dict[str, Any]:
    entry = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk((key or private_key()).public_key()))
    return {**entry, "kid": key_id, "alg": "RS256", "use": "sig", **more}


def token(
    *, key: Any = None, algorithm: str = "RS256", kid: str | None = "k1", **changes: Any
) -> str:
    """A valid token, except for the changes. A claim changed to None is left out."""
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": SUBJECT,
        "iat": now,
        "exp": now + 300,
        "careevidence_tenant": "tenant_alpha",
        "careevidence_roles": ["reviewer"],
        "careevidence_patients": ["patient_syn_01"],
        **changes,
    }
    claims = {name: value for name, value in claims.items() if value is not None}
    headers = {} if kid is None else {"kid": kid}
    signer = private_key() if key is None else key
    return jwt.encode(claims, signer, algorithm=algorithm, headers=headers)


class Issuer:
    """The key address of an issuer, which can rotate its keys or stop."""

    def __init__(self, *entries: dict[str, Any]) -> None:
        self.entries = list(entries)
        self.status = 200
        self.requests = 0
        self.now = 1000.0

    def keys(self) -> HttpSigningKeys:
        return HttpSigningKeys(
            KEYS_URL, transport=httpx.MockTransport(self._answer), timer=lambda: self.now
        )

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        assert str(request.url) == KEYS_URL
        return httpx.Response(self.status, json={"keys": self.entries})


def open_client(issuer: Issuer | None = None) -> TestClient:
    keys = (issuer or Issuer(published())).keys()
    return TestClient(create_app(LOGIN, signing_keys=keys))


def bearer(value: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {value}"}


def test_a_signed_token_opens_only_its_tenant_and_patients() -> None:
    client = open_client()
    items = client.get("/v1/cases", headers=bearer(token())).json()["items"]
    assert {(c["tenant_id"], c["patient_id"]) for c in items} == {
        ("tenant_alpha", "patient_syn_01")
    }
    without = client.get("/v1/cases", headers=bearer(token(careevidence_patients=None)))
    assert (without.status_code, without.json()["items"]) == (200, [])


def test_the_signed_roles_decide_what_the_caller_may_do() -> None:
    client = open_client()
    items = client.get("/v1/cases", headers=bearer(token())).json()["items"]
    url = f"/v1/cases/{items[0]['case_id']}/runs"
    body = {"policy_id": "p", "as_of": "2026-08-01T00:00:00Z", "configuration_id": "c"}
    codes = {
        role: client.post(
            url,
            json=body,
            headers={**bearer(token(careevidence_roles=[role])), "Idempotency-Key": role},
        ).status_code
        for role in ("reviewer", "public_demo")
    }
    assert codes == {"reviewer": 202, "public_demo": 401}


def _public_pem() -> bytes:
    return (
        private_key()
        .public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )


def _hmac_with_public_key() -> str:
    """The classic confusion: the public key used as a shared secret."""
    good = token()
    head = jwt.utils.base64url_encode(b'{"alg":"HS256","kid":"k1","typ":"JWT"}').decode()
    signed = f"{head}.{good.split('.')[1]}"
    mac = jwt.algorithms.HMACAlgorithm(jwt.algorithms.HMACAlgorithm.SHA256)
    signature = jwt.utils.base64url_encode(mac.sign(signed.encode(), _public_pem())).decode()
    return f"{signed}.{signature}"


def _changed_payload() -> str:
    head, _, signature = token().split(".")
    _, payload, _ = token(careevidence_roles=["admin"]).split(".")
    return f"{head}.{payload}.{signature}"


BAD: dict[str, Callable[[], str]] = {
    "no signature": lambda: token(key="", algorithm="none"),
    "public key as a secret": _hmac_with_public_key,
    "another algorithm": lambda: token(algorithm="RS512"),
    "another key": lambda: token(key=private_key("attacker")),
    "changed after signing": _changed_payload,
    "unknown key ID": lambda: token(kid="k2"),
    "no key ID": lambda: token(kid=None),
    "another issuer": lambda: token(iss="http://127.0.0.1:8180/realms/other"),
    "another audience": lambda: token(aud="careevidence-web"),
    "expired": lambda: token(iat=int(time.time()) - 400, exp=int(time.time()) - 100),
    "issued in the future": lambda: token(iat=int(time.time()) + 100),
    "not valid yet": lambda: token(nbf=int(time.time()) + 100),
    "lives too long": lambda: token(exp=int(time.time()) + 3600),
    "no issuer": lambda: token(iss=None),
    "no audience": lambda: token(aud=None),
    "no expiry": lambda: token(exp=None),
    "no issue time": lambda: token(iat=None),
    "no subject": lambda: token(sub=None),
    "no tenant": lambda: token(careevidence_tenant=None),
    "two tenants": lambda: token(careevidence_tenant=["tenant_alpha", "tenant_beta"]),
    "no role": lambda: token(careevidence_roles=None),
    "empty roles": lambda: token(careevidence_roles=[]),
    "unknown role": lambda: token(careevidence_roles=["reviewer", "root"]),
    "roles as text": lambda: token(careevidence_roles="admin"),
    "patients as text": lambda: token(careevidence_patients="patient_syn_01"),
    "unsafe patient": lambda: token(careevidence_patients=["../patient_syn_01"]),
    "too long": lambda: token(padding="x" * 9000),
    "not a token": lambda: "abc",
    "empty": lambda: "",
}


@pytest.mark.parametrize("name", BAD)
def test_a_bad_token_is_refused_without_a_reason(name: str) -> None:
    client, trace = open_client(), {"X-Request-ID": "req_fixed"}
    refused = client.get("/v1/cases", headers={**bearer(BAD[name]()), **trace})
    missing = client.get("/v1/cases", headers=trace)
    assert refused.status_code == missing.status_code == 401
    assert refused.text == missing.text
    assert refused.headers["www-authenticate"] == "Bearer"


def test_a_token_only_enters_as_one_bearer_header() -> None:
    client, good = open_client(), token()
    assert client.get("/v1/cases", headers={"Authorization": good}).status_code == 401
    assert client.get("/v1/cases", headers={"Authorization": f"Basic {good}"}).status_code == 401
    assert client.get("/v1/cases", params={"access_token": good}).status_code == 401
    twice = [("Authorization", f"Bearer {good}"), ("Authorization", f"Bearer {good}")]
    assert client.get("/v1/cases", headers=twice).status_code == 401


def test_the_development_headers_are_never_read_with_a_login() -> None:
    dev = {
        "X-Dev-Actor-Id": "attacker",
        "X-Dev-Tenant-Id": "tenant_beta",
        "X-Dev-Roles": "admin",
        "X-Dev-Patients": "patient_syn_07",
    }
    client = open_client()
    assert client.get("/v1/cases", headers=dev).status_code == 401
    items = client.get("/v1/cases", headers={**dev, **bearer(token())}).json()["items"]
    assert {(c["tenant_id"], c["patient_id"]) for c in items} == {
        ("tenant_alpha", "patient_syn_01")
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"enable_dev_identity": True},
        {"oidc_jwks_url": None},
        {"oidc_issuer": None},
        {"oidc_issuer": "issuer.example", "oidc_jwks_url": "file:///keys.json"},
        {"env": Environment.PUBLIC},
        {"env": Environment.STAGING},
    ],
)
def test_an_unsafe_login_configuration_stops_the_start(changes: dict[str, Any]) -> None:
    values: dict[str, Any] = {
        "enable_dev_identity": False,
        "oidc_issuer": ISSUER,
        "oidc_jwks_url": KEYS_URL,
    }
    with pytest.raises(ValueError, match="OIDC"):
        Settings(**{**values, **changes})


@pytest.mark.parametrize(
    "changes",
    [
        {"env": Environment.PUBLIC},
        {"env": Environment.STAGING},
        {"profile": ExecutionProfile.DEMO_FULL},
    ],
)
def test_the_api_does_not_start_without_a_login_outside_local_tests(
    changes: dict[str, Any],
) -> None:
    with pytest.raises(ValueError, match="CAREEVIDENCE_OIDC_ISSUER"):
        create_app(Settings(enable_dev_identity=False, **changes))


def test_a_new_key_works_and_an_invented_one_does_not_flood_the_issuer() -> None:
    issuer = Issuer(published())
    keys = issuer.keys()
    assert keys.find("k1") is not None
    issuer.entries = [published("k2", private_key("next"))]
    for number in range(50):
        assert keys.find(f"invented_{number}") is None
    assert issuer.requests == 1
    issuer.now += 10
    assert keys.find("k2") is not None
    assert keys.find("k1") is None  # a removed key stops working
    assert issuer.requests == 2


def test_known_keys_survive_a_short_outage_and_not_a_long_one() -> None:
    issuer = Issuer(published())
    keys = issuer.keys()
    assert keys.is_ready()
    issuer.status = 503
    issuer.now += 59 * 60
    assert keys.find("k1") is not None and keys.is_ready()
    issuer.now += 2 * 60
    assert not keys.is_ready()
    with pytest.raises(UpstreamUnavailableError):
        keys.find("k1")


def test_without_keys_the_answer_is_an_outage_and_not_a_refusal() -> None:
    issuer = Issuer(published())
    issuer.status = 500
    response = open_client(issuer).get("/v1/cases", headers=bearer(token()))
    assert response.status_code == 502
    assert response.headers["content-type"] == "application/problem+json"
    assert ISSUER not in response.text


@pytest.mark.parametrize(
    "entry",
    [
        published(use="enc"),
        published(alg="RSA-OAEP"),
        published(key=private_key("weak", 1024)),
        {"kty": "oct", "kid": "k1", "k": "c2VjcmV0", "alg": "HS256"},
        {"kty": "RSA", "kid": "k1"},
    ],
    ids=["encryption", "other_algorithm", "weak", "shared_secret", "broken"],
)
def test_a_key_that_cannot_sign_our_tokens_is_not_used(entry: dict[str, Any]) -> None:
    with pytest.raises(UpstreamUnavailableError):
        Issuer(entry).keys().find("k1")
