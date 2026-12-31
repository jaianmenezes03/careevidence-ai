"""Offline checks of the local Keycloak: a closed realm, and claims that no person can change."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from careevidence.adapters.config import Settings
from careevidence.domain.entities import Role
from careevidence.ingestion.cases import load_corpus_cases
from careevidence.security.tokens import ALGORITHM, MAX_LIFETIME_SECONDS

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
REALM_FILE = ROOT / "deploy" / "keycloak" / "careevidence-realm.json"
REALM: dict[str, Any] = json.loads(REALM_FILE.read_text(encoding="utf-8"))
SERVICE: dict[str, Any] = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))[
    "services"
]["keycloak"]
CLIENTS = {client["clientId"]: client for client in REALM["clients"]}
WEB = CLIENTS["careevidence-web"]
MAPPERS = {mapper["name"]: mapper for mapper in WEB["protocolMappers"]}


def test_the_server_is_pinned_bounded_and_only_on_localhost() -> None:
    assert SERVICE["profiles"] == ["demo-full", "identity"]
    assert "@sha256:" in SERVICE["image"] and "mem_limit" in SERVICE
    assert SERVICE["ports"] == ["127.0.0.1:${KEYCLOAK_PORT:-8180}:8080"]
    assert SERVICE["volumes"][0].endswith(f"/{REALM_FILE.name}:ro")


def test_the_realm_signs_as_the_api_expects_and_for_a_short_time() -> None:
    assert REALM["defaultSignatureAlgorithm"] == ALGORITHM
    assert REALM["accessTokenLifespan"] <= MAX_LIFETIME_SECONDS
    assert REALM["bruteForceProtected"] is True and REALM["registrationAllowed"] is False


def test_the_frontend_signs_in_only_with_a_code_and_pkce() -> None:
    assert WEB["publicClient"] is True and WEB["standardFlowEnabled"] is True
    assert WEB["attributes"]["pkce.code.challenge.method"] == "S256"
    for flow in ("implicitFlowEnabled", "directAccessGrantsEnabled", "serviceAccountsEnabled"):
        assert WEB[flow] is False
    assert not any("*" in url for url in (*WEB["redirectUris"], *WEB["webOrigins"]))
    assert CLIENTS["careevidence-api"]["bearerOnly"] is True


def test_the_claims_are_only_in_the_access_token_of_this_api() -> None:
    assert MAPPERS["api audience"]["config"]["included.client.audience"] == Settings().oidc_audience
    claims = {m["config"].get("claim.name") for m in MAPPERS.values()} - {None}
    assert claims == {"careevidence_tenant", "careevidence_roles", "careevidence_patients"}
    for mapper in MAPPERS.values():
        assert mapper["config"]["access.token.claim"] == "true"
        assert mapper["config"]["id.token.claim"] == "false"


def test_the_realm_has_exactly_the_roles_of_the_application() -> None:
    names = {role.value for role in Role}
    assert {r["name"] for r in REALM["roles"]["client"]["careevidence-api"]} == names
    (mapping,) = REALM["clientScopeMappings"]["careevidence-api"]
    assert (mapping["client"], set(mapping["roles"])) == ("careevidence-web", names)


@pytest.mark.security
def test_a_person_cannot_change_the_own_tenant_or_patients() -> None:
    (component,) = REALM["components"]["org.keycloak.userprofile.UserProfileProvider"]
    (text,) = component["config"]["kc.user.profile.config"]
    profile = json.loads(text)
    # Without the key, Keycloak ignores every other attribute. "DISABLED" is not a value it reads.
    assert "unmanagedAttributePolicy" not in profile
    attributes = {entry["name"]: entry["permissions"] for entry in profile["attributes"]}
    used = {name for user in REALM["users"] for name in user["attributes"]}
    assert used == {"careevidence_tenant", "careevidence_patients"}
    for name in used:
        assert attributes[name] == {"view": ["admin"], "edit": ["admin"]}


def test_every_user_sees_only_real_patients_of_one_tenant_and_no_password_is_stored() -> None:
    owners = {c.patient_id: c.tenant_id for c in load_corpus_cases(Settings().fhir_corpus)}
    for user in REALM["users"]:
        (tenant,) = user["attributes"]["careevidence_tenant"]
        patients = user["attributes"]["careevidence_patients"]
        assert patients and {owners[patient] for patient in patients} == {tenant}
        assert [c["value"] for c in user["credentials"]] == ["${REALM_USER_PASSWORD}"]
    assert "REALM_USER_PASSWORD" in SERVICE["environment"]
