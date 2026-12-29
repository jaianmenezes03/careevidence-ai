"""The contract holds for the in-memory retriever, so the other tests may rely on it."""

from __future__ import annotations

import pytest

from careevidence.ingestion.corpus import load_corpus
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.scope import PatientSearchScope, PolicySearchScope
from tests.contract.fhir_contract import FIXTURE_DIR
from tests.retrieval.builders import ExactRetriever, fixture_chunks
from tests.retrieval.retriever_contract import RetrieverContract, patient_world, policy_world


@pytest.fixture(scope="module")
def h1_chunks() -> list[IndexedChunk]:
    return fixture_chunks(load_corpus(FIXTURE_DIR / "fhir"))


@pytest.fixture
def patients() -> ExactRetriever[PatientSearchScope]:
    return ExactRetriever(patient_world())


@pytest.fixture
def policies() -> ExactRetriever[PolicySearchScope]:
    return ExactRetriever(policy_world())


@pytest.fixture
def h1(h1_chunks: list[IndexedChunk]) -> ExactRetriever[PatientSearchScope]:
    return ExactRetriever(h1_chunks)


class TestExactRetriever(RetrieverContract):
    pass
