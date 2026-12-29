"""Every quote of a label must be inside a chunk that the case may see. The cases are by hand."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.documents import RowSpan, TextSpan
from careevidence.domain.fhir import FhirReference, FhirScope
from careevidence.evaluation.scorers.retrieval import QuoteTarget
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.scope import PatientSource, PolicySource
from tests.retrieval.builders import indexed, pointer, sha
from tests.retrieval.evaluation.bench import BenchQuestion
from tests.retrieval.evaluation.reachability import unreachable_quotes
from tests.retrieval.evaluation.test_bench import case_in, questions
from tests.unit.test_bench_labels import COPY, FORM, SOURCE

PATIENT = FhirScope("actor", "tenant_alpha", "cbp_1")
AS_OF = case_in(DatasetSplit.TRAIN).case.as_of
EARLY = datetime(2026, 1, 1, tzinfo=UTC)
STARTS = {FORM: {"block_1": 0}, COPY: {"block_1": 0}}


def chunk(
    name: str,
    reference: FhirReference = FORM,
    *,
    span: tuple[int, int] = (0, len(SOURCE)),
    recorded_at: datetime = EARLY,
    superseded_at: datetime | None = None,
    patient_id: str = "cbp_1",
) -> IndexedChunk:
    version = pointer(reference.resource_id, int(reference.version or 0), recorded_at, EARLY)
    source = PatientSource("tenant_alpha", patient_id, version, "form", superseded_at)
    item = indexed(name, source, SOURCE[slice(*span)])
    return replace(item, chunk=replace(item.chunk, sources=(TextSpan("block_1", *span),)))


def missing(*chunks: IndexedChunk, question: BenchQuestion | None = None) -> list[tuple[str, int]]:
    """Name each unreachable quote by its source and its number of ranges."""
    found = unreachable_quotes(question or questions()["cbq_1"], chunks, STARTS, patient=PATIENT)
    assert all(isinstance(quote, QuoteTarget) for quote in found)
    return [(quote.source.source, len(quote.ranges)) for quote in found]


SERVICE_OF_FORM, SIGNATURE_OF_FORM, SERVICE_OF_COPY = (str(FORM), 2), (str(FORM), 1), (str(COPY), 2)


def test_quotes_in_different_chunks_of_the_source_are_reachable() -> None:
    parts = chunk("a", span=(0, 31)), chunk("b", span=(31, len(SOURCE)))
    assert missing(*parts, chunk("c", COPY)) == []


def test_every_alternative_is_checked_and_not_only_the_first_that_works() -> None:
    assert missing(chunk("a")) == [SERVICE_OF_COPY]
    assert missing(chunk("c", COPY)) == [SERVICE_OF_FORM, SIGNATURE_OF_FORM]


def test_a_quote_cut_between_two_chunks_is_unreachable() -> None:
    parts = chunk("a", span=(0, 40)), chunk("b", span=(40, len(SOURCE)))
    assert missing(*parts, chunk("c", COPY)) == [SIGNATURE_OF_FORM]


@pytest.mark.parametrize(
    "hidden",
    [
        chunk("a", recorded_at=AS_OF + timedelta(days=1)),
        chunk("a", superseded_at=AS_OF),
        chunk("a", patient_id="cbp_2"),
    ],
)
def test_a_chunk_that_the_case_may_not_see_does_not_count(hidden: IndexedChunk) -> None:
    assert missing(hidden, chunk("c", COPY)) == [SERVICE_OF_FORM, SIGNATURE_OF_FORM]


def test_a_chunk_with_rows_that_have_no_known_place_does_not_count() -> None:
    item = chunk("a")
    rows = (*item.chunk.sources, RowSpan("block_1", 0, 1))
    table = replace(item, chunk=replace(item.chunk, sources=rows))
    assert missing(table, chunk("c", COPY)) == [SERVICE_OF_FORM, SIGNATURE_OF_FORM]


def test_long_chunks_and_policy_sections_can_be_in_the_list() -> None:
    long = SOURCE + " filler" * 200
    item = chunk("a")
    parts = (TextSpan("block_1", 0, len(long)),)
    whole = replace(item, chunk=replace(item.chunk, text=long, sources=parts))
    policy = indexed("p", PolicySource("policy_1", "r1", "imaging", sha("policy"), EARLY))
    assert missing(whole, policy, chunk("c", COPY)) == []


@pytest.mark.parametrize("query_id", ["cbq_4", "cbq_5"])
def test_structured_and_unanswerable_queries_have_no_quote_to_find(query_id: str) -> None:
    assert missing(question=questions()[query_id]) == []
