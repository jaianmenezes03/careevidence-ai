"""The HAPI adapter honors the shared contract over a simulated server.

The proof against a real HAPI server belongs to the integration suite.
"""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest

from careevidence.adapters.fhir import build_fixture_reader, open_hapi_reader
from careevidence.domain.fhir import DocumentFilters
from careevidence.domain.ports import FhirReadPort
from careevidence.ingestion.corpus import Corpus
from tests.contract.fake_hapi import BASE_URL, FakeHapi
from tests.contract.fhir_contract import ALPHA_4, FIXTURE_DIR, LATER, FhirReadContract


@pytest.mark.contract
class TestHapiFhirReaderOffline(FhirReadContract):
    @pytest.fixture(scope="class")
    def server(self, corpus: Corpus) -> FakeHapi:
        return FakeHapi(corpus)

    @pytest.fixture(scope="class")
    def reader(self, server: FakeHapi) -> Iterator[FhirReadPort]:
        with open_hapi_reader(BASE_URL, transport=httpx.MockTransport(server)) as reader:
            yield reader

    def test_same_result_as_the_fixture_reader(self, reader: FhirReadPort) -> None:
        fixture = build_fixture_reader(FIXTURE_DIR / "fhir")
        assert reader.get_patient_context(
            ALPHA_4, "req_syn_007", LATER
        ) == fixture.get_patient_context(ALPHA_4, "req_syn_007", LATER)

    def test_only_allowlisted_get_queries_are_sent(
        self, reader: FhirReadPort, server: FakeHapi
    ) -> None:
        server.requests.clear()
        reader.get_patient_context(ALPHA_4, "req_syn_007", LATER)
        reader.list_documents(ALPHA_4, ALPHA_4.patient_id, DocumentFilters(as_of=LATER))
        assert {r.method for r in server.requests} == {"GET"}
        names = {name for r in server.requests for name in r.url.params}
        assert names == {"_id", "patient", "_count", "_getpages"}
        for request in server.requests:
            if "patient" in request.url.params:
                assert request.url.params["patient"] == "Patient/patient.syn.04"
