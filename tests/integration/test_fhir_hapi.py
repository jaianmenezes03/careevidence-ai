"""Proof against a real HAPI FHIR server. An unreachable server is a failure, never a skip.

Run it with ``uv run poe fhir-up`` and ``uv run poe test-integration``.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from careevidence.adapters.config import Settings
from careevidence.adapters.fhir import HapiLimits, build_fixture_reader, open_hapi_reader
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import DocumentFilters, FhirReference, ResourceType, from_fhir_id
from careevidence.domain.ports import FhirReadPort
from careevidence.ingestion.corpus import Corpus, load_corpus
from careevidence.ingestion.fhir_import import import_corpus, open_local_importer
from careevidence.ingestion.oracle import load_oracle
from tests.contract.fhir_contract import ALPHA_4, FIXTURE_DIR, FhirReadContract, scope_for

type Resource = dict[str, Any]

pytestmark = pytest.mark.integration


@pytest.fixture(scope="session")
def live_corpus() -> Corpus:
    """Make sure the server holds exactly the committed versions of the corpus."""
    corpus = load_corpus(FIXTURE_DIR / "fhir")
    with open_local_importer(Settings().fhir_base_url) as client:
        client.wait_until_ready(seconds=5, interval=1)
        import_corpus(client, corpus)
    return corpus


@pytest.fixture(scope="session")
def hapi_reader(live_corpus: Corpus) -> Iterator[FhirReadPort]:
    with open_hapi_reader(Settings().fhir_base_url) as reader:
        yield reader


@pytest.fixture(scope="session")
def fixture_reader() -> FhirReadPort:
    return build_fixture_reader(FIXTURE_DIR / "fhir")


@pytest.fixture(scope="session")
def raw_client(live_corpus: Corpus) -> Iterator[httpx.Client]:
    """Direct access for what the application adapter does not offer: validate and delete."""
    headers = {"Content-Type": "application/fhir+json"}
    base_url = Settings().fhir_base_url
    with httpx.Client(base_url=base_url, headers=headers, timeout=60, trust_env=False) as client:
        yield client


class TestLiveHapiReader(FhirReadContract):
    """The same contract suite that the fixture reader passes."""

    @pytest.fixture(scope="class")
    def reader(self, hapi_reader: FhirReadPort) -> FhirReadPort:
        return hapi_reader


def test_repeated_import_creates_no_new_versions(live_corpus: Corpus) -> None:
    with open_local_importer(Settings().fhir_base_url) as client:
        report = import_corpus(client, live_corpus)
    assert (report.created, report.unchanged) == (0, 318)


def test_every_version_matches_the_fixture_reader(
    live_corpus: Corpus, hapi_reader: FhirReadPort, fixture_reader: FhirReadPort
) -> None:
    """Projection, content hash, version ID, times and links are equal for all versions."""
    patient_of_tenant = {b.tenant_id: b.patient_id for b in live_corpus.bundles if b.patient_id}
    compared = 0
    for bundle in live_corpus.bundles:
        patient_id = bundle.patient_id or patient_of_tenant[bundle.tenant_id]
        scope = scope_for(patient_id, bundle.tenant_id)
        for resource in bundle.resources:
            reference = FhirReference(
                ResourceType(resource["resourceType"]),
                resource["id"],
                resource["meta"]["versionId"],
            )
            live = hapi_reader.read_resource(scope, reference)
            assert live == fixture_reader.read_resource(scope, reference)
            compared += 1
    assert compared == 318


@pytest.mark.parametrize("page_size", [2, 100])
def test_every_case_matches_the_fixture_reader(
    live_corpus: Corpus, fixture_reader: FhirReadPort, page_size: int
) -> None:
    """Point-in-time context and listings are equal, also when the server must page."""
    cases = load_oracle(FIXTURE_DIR / "oracle")
    assert len(cases) == 24
    limits = HapiLimits(page_size=page_size)
    with open_hapi_reader(Settings().fhir_base_url, limits=limits) as reader:
        for case in cases:
            scope = scope_for(case.patient_id, case.tenant_id)
            filters = DocumentFilters(as_of=case.as_of)
            assert reader.get_patient_context(
                scope, case.request_id, case.as_of
            ) == fixture_reader.get_patient_context(scope, case.request_id, case.as_of)
            assert reader.list_documents(
                scope, scope.patient_id, filters
            ) == fixture_reader.list_documents(scope, scope.patient_id, filters)


def test_deleted_record_reads_as_not_found(
    raw_client: httpx.Client, live_corpus: Corpus, hapi_reader: FhirReadPort
) -> None:
    """Uses its own record, which the corpus and the importer do not know about."""
    clinic = next(
        r for b in live_corpus.bundles for r in b.resources if r["id"] == "org.alpha.clinic"
    )
    probe = {**copy.deepcopy(clinic), "id": "org.alpha.deleted-probe"}
    path = f"Organization/{probe['id']}"
    assert from_fhir_id(probe["id"]) == "org_alpha_deleted-probe"
    assert raw_client.put(path, json=probe).status_code in {200, 201}
    hapi_reader.read_resource(ALPHA_4, FhirReference.parse(path))
    assert raw_client.delete(path).status_code == 200
    assert raw_client.get(path).status_code == 410
    with pytest.raises(NotFoundError):
        hapi_reader.read_resource(ALPHA_4, FhirReference.parse(path))


def _errors(client: httpx.Client, resource: Resource) -> list[str]:
    response = client.post(f"{resource['resourceType']}/$validate", json=resource)
    outcome = response.json()
    assert outcome["resourceType"] == "OperationOutcome"
    assert outcome["issue"], "the server must say that it validated the resource"
    errors = [
        i.get("diagnostics", "") for i in outcome["issue"] if i["severity"] in {"error", "fatal"}
    ]
    assert errors or response.status_code == 200
    return errors


def test_server_validation_finds_no_errors(raw_client: httpx.Client, live_corpus: Corpus) -> None:
    resources = [r for b in live_corpus.bundles for r in b.resources]
    failures = {
        f"{r['resourceType']}/{r['id']}": errors
        for r in resources
        if (errors := _errors(raw_client, r))
    }
    assert failures == {}


def test_server_validation_detects_a_broken_record(
    raw_client: httpx.Client, live_corpus: Corpus
) -> None:
    """Control for the test above: the server really applies the R4 rules."""
    observation = next(
        r for b in live_corpus.bundles for r in b.resources if r["resourceType"] == "Observation"
    )
    broken = {k: v for k, v in observation.items() if k != "code"}
    assert any("Observation.code" in e for e in _errors(raw_client, broken))
