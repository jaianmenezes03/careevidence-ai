"""Input limits and malformed engine answers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.retrieval.contracts import (
    MAX_QUERY_CHARS,
    Hit,
    Leg,
    LegResult,
    SearchQuery,
)
from careevidence.retrieval.scope import PatientSearchScope, PatientSource, PolicySource
from tests.retrieval.builders import indexed, pointer, sha

NOW = datetime(2026, 6, 1, tzinfo=UTC)
SOURCE = PatientSource("tenant_a", "patient_1", pointer("doc.1", 1, NOW, NOW), "letter")
SCOPE = PatientSearchScope(FhirScope("actor", "tenant_a", "patient_1"), NOW)


@pytest.mark.parametrize("text", ["", " \n", "x" * (MAX_QUERY_CHARS + 1)])
def test_query_text_is_bounded(text: str) -> None:
    with pytest.raises(ValidationError):
        SearchQuery(text)


def test_query_text_stays_out_of_logs() -> None:
    assert "Danette" not in repr(SearchQuery("Danette"))


def test_document_filters_exclude_policies() -> None:
    policy = PolicySource("policy-x", "v1", "s1", sha("x"), NOW)
    assert SearchQuery("x").matches(policy)
    assert not SearchQuery("x", document_type="letter").matches(policy)


@pytest.mark.parametrize("score", [float("nan"), float("inf")])
def test_scores_must_be_finite(score: float) -> None:
    with pytest.raises(ValidationError):
        Hit(indexed("a", SOURCE), score)


@pytest.mark.parametrize("ranked", [[("a", 1.0), ("a", 0.5)], [("a", 0.5), ("b", 1.0)]])
def test_repeated_or_unsorted_hits_are_refused(ranked: list[tuple[str, float]]) -> None:
    hits = tuple(Hit(indexed(name, SOURCE), score) for name, score in ranked)
    with pytest.raises(UpstreamDataError):
        LegResult(SCOPE, SearchQuery("x"), Leg.LEXICAL, "test", "index_1", hits)


def test_dates_must_make_sense() -> None:
    with pytest.raises(ValidationError):
        PatientSearchScope(SCOPE.patient, datetime(2026, 6, 1))
    with pytest.raises(ValidationError):
        PatientSource("tenant_a", "patient_1", SOURCE.pointer, "letter", NOW - timedelta(days=1))
