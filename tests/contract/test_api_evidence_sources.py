"""Citations of FHIR records and policies, and the list of citations of a case."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import update

from careevidence.adapters.citations import HapiCitations, RegistryCitations
from careevidence.adapters.db import document_version_table, evidence_reference_table
from careevidence.adapters.fhir.projection import content_sha256, quoted_value
from careevidence.domain.documents import DocumentState
from careevidence.domain.errors import NotFoundError, UpstreamDataError, UpstreamUnavailableError
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PolicyLocator
from careevidence.domain.fhir import DocumentFilters, FhirReference, FhirScope, from_fhir_id
from careevidence.domain.policy import requirement_sha256
from careevidence.ingestion.corpus import load_corpus
from tests.contract.evidence_support import (
    PATIENT,
    POLICIES,
    RECORDS,
    SCOPE,
    EvidenceApi,
    headers,
    open_api,
)

pytestmark = pytest.mark.contract

DOCUMENT = "DocumentReference/doc.syn.003.02/_history/1"
TEXT = "/content/0/attachment/data"
FAMILY = POLICIES.get("fictional-policy-referral")
REVISION = next(r for r in FAMILY.revisions if r.effective_from is not None)
REQUIREMENT = REVISION.requirements[0]


@pytest.fixture
def api(tmp_path: Path) -> Iterator[EvidenceApi]:
    opened = open_api(tmp_path)
    yield opened
    opened.engine.dispose()


def _resource(reference: str) -> dict[str, Any]:
    """Read the committed corpus directly, without the reader under test."""
    kind, fhir_id, _, version = reference.split("/")
    (found,) = [
        resource
        for bundle in load_corpus(Path("data/fixtures/h1/fhir")).bundles
        for resource in bundle.resources
        if (resource["resourceType"], resource["id"], resource["meta"]["versionId"])
        == (kind, fhir_id, version)
    ]
    return found


def _record_citation(reference: str = DOCUMENT, pointer: str = TEXT) -> EvidenceRef:
    parsed = FhirReference.parse(reference)
    return EvidenceRef(
        tenant_id=SCOPE.tenant_id,
        patient_id=SCOPE.patient_id,
        source_id=from_fhir_id(parsed.resource_id),
        source_version=str(parsed.version),
        source_sha256=content_sha256(_resource(reference)),
        locator=FhirLocator(parsed, pointer),
    )


def _policy_citation() -> EvidenceRef:
    assert REVISION.effective_from is not None
    return EvidenceRef(
        tenant_id=SCOPE.tenant_id,
        patient_id=SCOPE.patient_id,
        source_id=FAMILY.policy_id,
        source_version=REVISION.revision,
        source_sha256=requirement_sha256(FAMILY.policy_id, REVISION, REQUIREMENT),
        locator=PolicyLocator(
            FAMILY.policy_id,
            REVISION.revision,
            REQUIREMENT.requirement_id,
            REVISION.effective_from,
        ),
    )


def _read(api: EvidenceApi, citation: EvidenceRef) -> httpx.Response:
    api.repository.add_evidence(SCOPE, citation)
    return api.client.get(f"/v1/evidence/{citation.evidence_id}", headers=headers())


def test_a_record_citation_has_its_text_title_and_dates(api: EvidenceApi) -> None:
    citation, resource = _record_citation(), _resource(DOCUMENT)
    response = _read(api, citation)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert body.pop("quote") == _plain_text(resource)
    assert body == {
        "evidence_id": citation.evidence_id,
        "source_id": "doc_syn_003_02",
        "source_title": resource["type"]["coding"][0]["display"],
        "source_version": "1",
        "source_sha256": citation.source_sha256,
        "recorded_at": "2026-02-04T15:00:00Z",
        "effective_at": "2026-02-04T14:00:00Z",
        "supersedes": None,
        "locator": {"kind": "fhir", "reference": DOCUMENT, "json_pointer": TEXT},
    }
    assert api.audit() == [("tenant_alpha", "evidence.read", citation.evidence_id, "allowed")]


def _plain_text(resource: dict[str, Any]) -> str:
    return base64.b64decode(resource["content"][0]["attachment"]["data"]).decode("utf-8")


def test_a_policy_citation_has_the_requirement_and_its_policy(api: EvidenceApi) -> None:
    citation = _policy_citation()
    body = _read(api, citation).json()
    assert REVISION.effective_from is not None
    start = REVISION.effective_from.astimezone(UTC).isoformat().replace("+00:00", "Z")
    assert body == {
        "evidence_id": citation.evidence_id,
        "source_id": FAMILY.policy_id,
        "source_title": FAMILY.title,
        "source_version": REVISION.revision,
        "source_sha256": citation.source_sha256,
        "quote": REQUIREMENT.description,
        "recorded_at": None,
        "effective_at": start,
        "supersedes": None,
        "locator": {
            "kind": "policy",
            "policy_id": FAMILY.policy_id,
            "revision": REVISION.revision,
            "section": REQUIREMENT.requirement_id,
            "effective_from": start,
        },
    }


@pytest.mark.parametrize("make", [_record_citation, _policy_citation], ids=["record", "policy"])
@pytest.mark.parametrize(
    "change", [{"source_sha256": "0" * 64}, {"source_version": "9"}, {"source_id": "other"}]
)
def test_a_citation_that_differs_from_its_source_is_refused(
    api: EvidenceApi, make: Any, change: dict[str, str]
) -> None:
    response = _read(api, replace(make(), **change))
    assert response.status_code == 502
    assert [row[3] for row in api.audit()] == ["invalid"]


def test_a_pointer_to_nothing_is_refused(api: EvidenceApi) -> None:
    assert _read(api, _record_citation(pointer="/content/7/title")).status_code == 502


def test_a_citation_of_another_patients_record_is_hidden(api: EvidenceApi) -> None:
    """The citation belongs to the caller, but the record it names does not."""
    foreign = next(
        view
        for patient in ("patient_syn_01", "patient_syn_03")
        for view in RECORDS.list_documents(
            FhirScope("a", "tenant_alpha", patient),
            patient,
            DocumentFilters(datetime(2027, 1, 1, tzinfo=UTC)),
        )
    )
    response = _read(api, _record_citation(str(foreign.pointer.reference)))
    assert response.status_code == 404
    assert [row[3] for row in api.audit()] == ["denied"]


@pytest.mark.parametrize("change", [{"section": "gone"}, {"revision": "gone"}])
def test_a_section_that_left_the_registry_is_not_found(change: dict[str, str]) -> None:
    locator = _policy_citation().locator
    assert isinstance(locator, PolicyLocator)
    with pytest.raises(NotFoundError):
        RegistryCitations(POLICIES).read_cited(replace(locator, **change))


def test_a_fhir_server_that_is_down_is_an_outage() -> None:
    locator = _record_citation().locator
    assert isinstance(locator, FhirLocator)
    with pytest.raises(UpstreamUnavailableError):
        HapiCitations("http://127.0.0.1:9/fhir").read_cited(SCOPE, locator)


@pytest.mark.parametrize(
    ("pointer", "text"),
    [("/a~1b", "slash"), ("/c~0d", "tilde"), ("/list/1", "2.50"), ("/list/2", '{"k": "é"}')],
)
def test_a_pointer_reads_one_value(pointer: str, text: str) -> None:
    resource = {"a/b": "slash", "c~d": "tilde", "list": ["0", "2.50", {"k": "é"}]}
    assert quoted_value(resource, pointer) == text


@pytest.mark.parametrize("pointer", ["/list/-1", "/list/01", "/list/9", "/no", "/text/0"])
def test_a_pointer_never_guesses(pointer: str) -> None:
    with pytest.raises(UpstreamDataError):
        quoted_value({"list": ["0", "1"], "text": "abc"}, pointer)


def test_every_part_of_a_requirement_changes_its_hash() -> None:
    first = requirement_sha256(FAMILY.policy_id, REVISION, REQUIREMENT)
    later = datetime(2030, 1, 1, tzinfo=UTC)
    others = [
        requirement_sha256("other", REVISION, REQUIREMENT),
        requirement_sha256(FAMILY.policy_id, replace(REVISION, revision="other"), REQUIREMENT),
        requirement_sha256(FAMILY.policy_id, replace(REVISION, effective_to=later), REQUIREMENT),
        requirement_sha256(FAMILY.policy_id, REVISION, replace(REQUIREMENT, description="x")),
        requirement_sha256(FAMILY.policy_id, REVISION, replace(REQUIREMENT, max_age_days=999)),
    ]
    assert len({first, *others}) == len(others) + 1


# The patient of the stored citations has no case in the H0 fixture, so the case is moved.
def _case_of_the_patient(api: EvidenceApi) -> str:
    use_case = api.client.app.state.get_case_use_case  # type: ignore[attr-defined]
    cases = use_case._case_repo._cases
    key, case = next((k, c) for k, c in cases.items() if c.tenant_id == SCOPE.tenant_id)
    cases[key] = replace(case, patient_id=PATIENT)
    return str(case.case_id)


def test_the_citations_of_a_case_come_in_pages_without_quotes(api: EvidenceApi) -> None:
    extra = [_record_citation(), _policy_citation()]
    for citation in extra:
        api.repository.add_evidence(SCOPE, citation)
    kinds = {c.evidence_id: "page" for c in api.citations}
    kinds |= {extra[0].evidence_id: "fhir", extra[1].evidence_id: "policy"}
    url = f"/v1/cases/{_case_of_the_patient(api)}/evidence"
    seen: list[dict[str, str]] = []
    after: str | None = None
    while True:
        query: dict[str, Any] = {"limit": 5} | ({"after": after} if after else {})
        response = api.client.get(url, params=query, headers=headers())
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        body = response.json()
        seen += body["items"]
        after = body["next_after"]
        if after is None:
            break
        assert len(body["items"]) == 5
    assert {item["evidence_id"]: item["kind"] for item in seen} == kinds
    assert [item["evidence_id"] for item in seen] == sorted(kinds)
    assert all(
        item.keys() == {"evidence_id", "kind", "source_id", "source_version"} for item in seen
    )
    assert {row[1] for row in api.audit()} == {"evidence.list"}
    for item in seen:
        link = f"/v1/evidence/{item['evidence_id']}"
        assert api.client.get(link, headers=headers()).status_code == 200


def test_a_full_last_page_has_no_next(api: EvidenceApi) -> None:
    url = f"/v1/cases/{_case_of_the_patient(api)}/evidence"
    body = api.client.get(url, params={"limit": len(api.citations)}, headers=headers()).json()
    assert (len(body["items"]), body["next_after"]) == (len(api.citations), None)


@pytest.mark.parametrize("state", [DocumentState.FAILED, DocumentState.INCOMPLETE])
def test_citations_of_an_unusable_document_are_not_listed(
    api: EvidenceApi, state: DocumentState
) -> None:
    api.repository.add_evidence(SCOPE, _policy_citation())
    reason = "script" if state is DocumentState.FAILED else None
    with api.engine.begin() as connection:
        connection.execute(
            update(document_version_table).values(state=state.value, failure_reason=reason)
        )
    url = f"/v1/cases/{_case_of_the_patient(api)}/evidence"
    items = api.client.get(url, headers=headers()).json()["items"]
    assert [item["kind"] for item in items] == ["policy"]


@pytest.mark.security
@pytest.mark.parametrize(
    "identity",
    [headers(tenant="tenant_beta"), headers("patient_syn_01"), headers("")],
    ids=["tenant", "patient", "empty"],
)
def test_the_list_of_a_case_out_of_scope_is_like_a_missing_case(
    api: EvidenceApi, identity: dict[str, str]
) -> None:
    url = f"/v1/cases/{_case_of_the_patient(api)}/evidence"
    denied = api.client.get(url, headers=identity)
    absent = api.client.get("/v1/cases/missing/evidence", headers=headers())
    assert (denied.status_code, denied.content) == (404, absent.content)


@pytest.mark.security
def test_an_altered_citation_stops_the_list(api: EvidenceApi) -> None:
    with api.engine.begin() as connection:
        connection.execute(
            update(evidence_reference_table)
            .where(evidence_reference_table.c.evidence_id == api.cell.evidence_id)
            .values(locator_json=json.dumps(["x"]))
        )
    url = f"/v1/cases/{_case_of_the_patient(api)}/evidence"
    assert api.client.get(url, headers=headers()).status_code == 502
    assert [row[3] for row in api.audit()] == ["invalid"]


@pytest.mark.parametrize("query", [{"limit": 0}, {"limit": 201}, {"after": "x"}])
def test_the_page_is_bounded(api: EvidenceApi, query: dict[str, Any]) -> None:
    url = f"/v1/cases/{_case_of_the_patient(api)}/evidence"
    assert api.client.get(url, params=query, headers=headers()).status_code == 422
