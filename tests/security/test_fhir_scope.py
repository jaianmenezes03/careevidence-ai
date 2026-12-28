"""The reader never trusts its source: wrong, untagged or malformed records are refused."""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

import pytest

from careevidence.adapters.fhir.projection import content_sha256
from careevidence.adapters.fhir.reader import ScopedFhirReader
from careevidence.domain.errors import NotFoundError, UpstreamDataError
from careevidence.domain.fhir import DocumentFilters, FhirReference, ResourceType
from careevidence.ingestion.corpus import load_corpus
from tests.contract.fhir_contract import ALPHA_4, AMENDED_ORDER, FIXTURE_DIR

type Resource = dict[str, Any]

LATER = datetime(2027, 1, 1, tzinfo=UTC)


class MisbehavingSource:
    """Returns the same records whatever is asked."""

    def __init__(self, *resources: Resource) -> None:
        self._resources = resources

    def read(self, reference: FhirReference) -> Resource | None:
        return self._resources[0] if self._resources else None

    def patient_versions(
        self, patient_id: str, types: Iterable[ResourceType]
    ) -> Iterable[Resource]:
        return self._resources


def _resource(patient_id: str, resource_id: str) -> Resource:
    corpus = load_corpus(FIXTURE_DIR / "fhir")
    found = next(
        r
        for b in corpus.bundles
        if b.patient_id == patient_id
        for r in b.resources
        if r["id"] == resource_id
    )
    return copy.deepcopy(found)


@pytest.mark.security
@pytest.mark.parametrize(
    ("patient_id", "resource_id"),
    [("patient_syn_05", "doc.syn.009.01"), ("patient_syn_10", "doc.syn.019.01")],
)
def test_foreign_record_from_source_is_refused(patient_id: str, resource_id: str) -> None:
    foreign = _resource(patient_id, resource_id)
    reader = ScopedFhirReader(MisbehavingSource(foreign))
    reference = FhirReference(ResourceType.DOCUMENT_REFERENCE, resource_id)
    with pytest.raises(NotFoundError):
        reader.read_resource(ALPHA_4, reference)
    with pytest.raises(UpstreamDataError) as caught:
        reader.list_documents(ALPHA_4, ALPHA_4.patient_id, DocumentFilters(as_of=LATER))
    assert resource_id not in caught.value.message
    assert patient_id not in caught.value.message


@pytest.mark.security
@pytest.mark.parametrize(
    "break_ownership",
    [
        lambda r: r["meta"].pop("tag"),
        lambda r: r["meta"]["tag"].append({**r["meta"]["tag"][0], "code": "tenant_beta"}),
        lambda r: r.pop("subject"),
        lambda r: r["subject"].update(reference="Patient/patient.syn.05"),
        lambda r: r["subject"].update(reference="https://example.org/Patient/patient.syn.04"),
        lambda r: r.pop("meta"),
        lambda r: r.update(resourceType="Claim"),
    ],
)
def test_record_without_clear_owner_is_refused(break_ownership: Callable[[Resource], Any]) -> None:
    record = _resource("patient_syn_04", AMENDED_ORDER.resource_id)
    break_ownership(record)
    with pytest.raises(NotFoundError):
        ScopedFhirReader(MisbehavingSource(record)).read_resource(ALPHA_4, AMENDED_ORDER)


@pytest.mark.security
@pytest.mark.parametrize(
    "corrupt",
    [
        lambda r: r.update(id="doc.syn.008.01"),
        lambda r: r["meta"].pop("versionId"),
        lambda r: r.pop("extension"),
        lambda r: r["extension"][0].update(valueInstant="yesterday"),
        lambda r: r["extension"][0].update(valueInstant="2026-05-18T15:00:00"),
        lambda r: r.pop("type"),
        lambda r: r["context"]["related"][0].update(reference="urn:uuid:1"),
    ],
)
def test_malformed_owned_record_is_an_upstream_error(corrupt: Callable[[Resource], Any]) -> None:
    record = _resource("patient_syn_04", AMENDED_ORDER.resource_id)
    corrupt(record)
    with pytest.raises(UpstreamDataError) as caught:
        ScopedFhirReader(MisbehavingSource(record)).read_resource(ALPHA_4, AMENDED_ORDER)
    assert "doc.syn" not in caught.value.message


@pytest.mark.security
def test_deeply_nested_record_is_an_upstream_error() -> None:
    record = _resource("patient_syn_04", AMENDED_ORDER.resource_id)
    nested: Resource = {}
    for _ in range(5000):
        nested = {"a": nested}
    record["extra"] = nested
    with pytest.raises(UpstreamDataError):
        ScopedFhirReader(MisbehavingSource(record)).read_resource(ALPHA_4, AMENDED_ORDER)


@pytest.mark.security
def test_wrong_version_from_source_is_an_upstream_error() -> None:
    record = _resource("patient_syn_04", AMENDED_ORDER.resource_id)
    with pytest.raises(UpstreamDataError):
        ScopedFhirReader(MisbehavingSource(record)).read_resource(ALPHA_4, AMENDED_ORDER, "2")


@pytest.mark.unit
def test_content_hash_ignores_only_server_managed_metadata() -> None:
    record = _resource("patient_syn_04", AMENDED_ORDER.resource_id)
    served = copy.deepcopy(record)
    served["meta"].update(versionId="7", lastUpdated="2030-01-01T00:00:00Z", source="#req1")
    assert content_sha256(served) == content_sha256(record)
    served["meta"]["source"] = "https://example.org/other#req1"
    assert content_sha256(served) != content_sha256(record)
    del served["meta"]["source"]
    served["status"] = "entered-in-error"
    assert content_sha256(served) != content_sha256(record)


@pytest.mark.unit
@pytest.mark.parametrize(("older", "newer"), [("1", "2"), ("9", "10")])
@pytest.mark.parametrize("newest_first", [False, True])
def test_newest_version_wins_when_recorded_at_the_same_time(
    older: str, newer: str, newest_first: bool
) -> None:
    versions = []
    for version in (older, newer):
        record = _resource("patient_syn_04", "doc.syn.008.01")
        record["meta"]["versionId"] = version
        versions.append(record)
    if newest_first:
        versions.reverse()
    documents = ScopedFhirReader(MisbehavingSource(*versions)).list_documents(
        ALPHA_4, ALPHA_4.patient_id, DocumentFilters(as_of=LATER)
    )
    assert [d.pointer.reference.version for d in documents] == [newer]
