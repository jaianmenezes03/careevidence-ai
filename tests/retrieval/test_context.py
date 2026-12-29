"""Context packing: budget, neighbours, source spread, and references to the exact source."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.domain.documents import ChildChunk, TextSpan
from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.evidence import FhirLocator, PolicyLocator
from careevidence.domain.fhir import FhirReference, FhirScope
from careevidence.ingestion.corpus import load_corpus
from careevidence.retrieval.context import (
    ContextConfig,
    OmissionReason,
    build_context,
    evidence_for,
)
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    PolicySearchScope,
    PolicySource,
    SearchScope,
    Source,
    Visibility,
)
from tests.contract.fhir_contract import FIXTURE_DIR, scope_for
from tests.retrieval.builders import fixture_chunks, pointer, sha

NOW = datetime(2026, 6, 1, tzinfo=UTC)
DAY = timedelta(days=1)
PATIENT = FhirScope("actor", "tenant_a", "patient_1")
SCOPE = PatientSearchScope(PATIENT, NOW)


def document(name: str, version: int = 1) -> PatientSource:
    return PatientSource("tenant_a", "patient_1", pointer(name, version, NOW, NOW), "letter")


LETTER, REPORT = document("letter.1"), document("report.1")


def part(source: Source, parent: str, order: int, tokens: int = 10) -> IndexedChunk:
    text = f"{parent} part {order}"
    return IndexedChunk(
        ChildChunk(
            chunk_id=f"{parent}_{order}",
            parent_id=parent,
            sibling_order=order,
            text=text,
            sources=(TextSpan("block_1", 0, len(text)),),
            chunk_hash=sha(text),
            splitter_version="test",
            token_count=tokens,
        ),
        source,
    )


class Siblings:
    """Returns what it was given, in reverse order, and keeps every call."""

    def __init__(self, *items: IndexedChunk) -> None:
        self._items = items
        self.calls: list[str] = []

    def siblings(self, scope: SearchScope, parent_id: str) -> Sequence[IndexedChunk]:
        self.calls.append(parent_id)
        return self._items[::-1]


def names(items: Sequence[IndexedChunk]) -> list[str]:
    return [i.chunk.chunk_id for i in items]


FAMILY = tuple(part(LETTER, "a", order) for order in range(6))


def test_defaults_keep_the_ranking_and_read_no_neighbour() -> None:
    ranked = [part(LETTER, "a", 3), part(REPORT, "b", 0), part(LETTER, "a", 1)]
    port = Siblings()
    found = build_context(SCOPE, ranked, port, patient=PATIENT)
    assert [(p.item, p.rank, p.before, p.after) for p in found.passages] == [
        (item, rank, (), ()) for rank, item in enumerate(ranked, start=1)
    ]
    assert (found.omitted, found.token_count, port.calls) == ((), 30, [])


def test_the_default_budget_is_eight_chunks() -> None:
    ranked = [part(LETTER, f"p{i}", 0) for i in range(10)]
    found = build_context(SCOPE, ranked, Siblings(), patient=PATIENT)
    assert names([p.item for p in found.passages]) == [f"p{i}_0" for i in range(8)]
    assert [(o.chunk_id, o.reason) for o in found.omitted] == [
        ("p8_0", OmissionReason.CHUNK_LIMIT),
        ("p9_0", OmissionReason.CHUNK_LIMIT),
    ]


def test_a_chunk_that_does_not_fit_is_reported_and_smaller_ones_still_enter() -> None:
    ranked = [part(LETTER, "a", 0, 60), part(LETTER, "b", 0, 50), part(LETTER, "c", 0, 40)]
    found = build_context(
        SCOPE, ranked, Siblings(), patient=PATIENT, config=ContextConfig(max_tokens=100)
    )
    assert [(p.item.chunk.chunk_id, p.rank) for p in found.passages] == [("a_0", 1), ("c_0", 3)]
    assert [(o.chunk_id, o.reason) for o in found.omitted] == [("b_0", OmissionReason.TOKEN_LIMIT)]
    assert found.token_count == 100


def test_nothing_found_is_not_the_same_as_nothing_fitted() -> None:
    assert build_context(SCOPE, [], Siblings(), patient=PATIENT).no_evidence
    tight = ContextConfig(max_tokens=5)
    found = build_context(SCOPE, FAMILY[:1], Siblings(), patient=PATIENT, config=tight)
    assert found.passages == () and not found.no_evidence


def test_source_limit_prefers_other_sources_then_fills_the_places_left() -> None:
    ranked = [*(part(LETTER, "a", i) for i in range(3)), part(REPORT, "b", 0)]
    for size, expected in ((2, ["a_0", "b_0"]), (3, ["a_0", "a_1", "b_0"])):
        config = ContextConfig(max_chunks=size, max_per_source=1)
        found = build_context(SCOPE, ranked, Siblings(), patient=PATIENT, config=config)
        assert names([p.item for p in found.passages]) == expected


def test_neighbours_are_the_nearest_ones_in_reading_order() -> None:
    config = ContextConfig(neighbours=2)
    found = build_context(SCOPE, [FAMILY[2]], Siblings(*FAMILY), patient=PATIENT, config=config)
    passage = found.passages[0]
    assert names(passage.before) == ["a_0", "a_1"]
    assert names(passage.after) == ["a_3", "a_4"]
    assert found.token_count == 50


def test_neighbours_never_repeat_a_chunk_or_leave_a_gap() -> None:
    ranked = [FAMILY[1], FAMILY[3]]
    config = ContextConfig(neighbours=5)
    found = build_context(SCOPE, ranked, Siblings(*FAMILY), patient=PATIENT, config=config)
    first, second = found.passages
    assert (names(first.before), names(first.after)) == (["a_0"], ["a_2"])
    assert (names(second.before), names(second.after)) == ([], ["a_4", "a_5"])


def test_neighbours_stop_at_the_token_limit() -> None:
    family = [part(LETTER, "a", i, size) for i, size in enumerate((5, 50, 10, 20, 5))]
    config = ContextConfig(max_tokens=40, neighbours=2)
    found = build_context(SCOPE, [family[2]], Siblings(*family), patient=PATIENT, config=config)
    # a_1 is too big, so a_0 behind it stays out although it would fit.
    assert names(found.passages[0].before) == []
    assert names(found.passages[0].after) == ["a_3", "a_4"]
    assert found.token_count == 35


def test_every_ranked_chunk_enters_before_any_neighbour() -> None:
    other = part(REPORT, "b", 0, 20)
    config = ContextConfig(max_tokens=40, neighbours=3)
    port = Siblings(*FAMILY)
    found = build_context(SCOPE, [FAMILY[0]], port, patient=PATIENT, config=config)
    assert found.token_count == 40

    class Both(Siblings):
        def siblings(self, scope: SearchScope, parent_id: str) -> Sequence[IndexedChunk]:
            return FAMILY if parent_id == "a" else (other,)

    both = build_context(SCOPE, [FAMILY[0], other], Both(), patient=PATIENT, config=config)
    assert names([p.item for p in both.passages]) == ["a_0", "b_0"]
    assert names(both.passages[0].after) == ["a_1"]


FOREIGN = (
    replace(LETTER, patient_id="patient_2"),
    replace(LETTER, tenant_id="tenant_b"),
    replace(LETTER, pointer=pointer("letter.1", 1, NOW + DAY, NOW)),
    replace(LETTER, pointer=pointer("letter.1", 1, NOW, NOW + DAY)),
    replace(LETTER, superseded_at=NOW),
    PolicySource("policy_1", "r1", "s1", sha("p"), NOW),
)


@pytest.mark.security
@pytest.mark.parametrize("source", FOREIGN)
def test_ranked_chunks_and_neighbours_are_checked_against_the_scope(source: Source) -> None:
    with pytest.raises(UpstreamDataError):
        build_context(SCOPE, [part(source, "a", 0)], Siblings(), patient=PATIENT)
    config = ContextConfig(neighbours=1)
    family = Siblings(FAMILY[0], part(source, "a", 1))
    with pytest.raises(UpstreamDataError):
        build_context(SCOPE, [FAMILY[0]], family, patient=PATIENT, config=config)


@pytest.mark.security
@pytest.mark.parametrize(
    "family",
    [
        (),
        (FAMILY[1],),
        (FAMILY[0], FAMILY[2]),
        (FAMILY[0], FAMILY[1], FAMILY[1]),
        (FAMILY[0], part(LETTER, "b", 1)),
        (FAMILY[0], part(REPORT, "a", 1)),
        (part(LETTER, "a", 0, tokens=11), FAMILY[1]),
    ],
)
def test_a_family_that_does_not_match_the_chunk_is_refused(
    family: tuple[IndexedChunk, ...],
) -> None:
    config = ContextConfig(neighbours=1)
    with pytest.raises(UpstreamDataError):
        build_context(SCOPE, [FAMILY[0]], Siblings(*family), patient=PATIENT, config=config)


@pytest.mark.security
def test_evidence_for_another_patient_is_refused() -> None:
    other = FhirScope("actor", "tenant_a", "patient_2")
    with pytest.raises(ValidationError):
        build_context(SCOPE, [], Siblings(), patient=other)
    with pytest.raises(ValidationError):
        evidence_for(LETTER, other)


def test_repeated_chunks_and_invalid_budgets_are_refused() -> None:
    with pytest.raises(ValidationError):
        build_context(SCOPE, [FAMILY[0], FAMILY[0]], Siblings(), patient=PATIENT)
    for change in ({"max_chunks": 0}, {"max_tokens": 0}, {"max_per_source": 0}, {"neighbours": -1}):
        with pytest.raises(ValidationError):
            ContextConfig(**change)


def test_policy_evidence_names_the_revision_and_the_patient_of_the_request() -> None:
    source = PolicySource("policy_1", "r2", "imaging", sha("policy"), NOW)
    scope = PolicySearchScope("policy_1", "r2", NOW)
    found = build_context(scope, [part(source, "a", 0)], Siblings(), patient=PATIENT)
    evidence = found.passages[0].evidence
    assert evidence.locator == PolicyLocator("policy_1", "r2", "imaging", NOW)
    assert (evidence.tenant_id, evidence.patient_id) == ("tenant_a", "patient_1")
    assert (evidence.source_id, evidence.source_version) == ("policy_1", "r2")
    assert evidence.source_sha256 == sha("policy")
    with pytest.raises(UpstreamDataError):
        evidence_for(replace(source, effective_from=None), PATIENT)


def test_an_unknown_effective_date_stays_flagged() -> None:
    undated = replace(LETTER, pointer=pointer("letter.1", 1, NOW, None))
    found = build_context(SCOPE, [part(undated, "a", 0)], Siblings(), patient=PATIENT)
    assert found.passages[0].visibility is Visibility.UNDATED


def test_every_fixture_reference_resolves_to_its_exact_version() -> None:
    corpus = load_corpus(FIXTURE_DIR / "fhir")
    stored = {
        (r["id"], r["meta"]["versionId"]): r
        for bundle in corpus.bundles
        for r in bundle.resources
        if r["resourceType"] == "DocumentReference"
    }
    checked = 0
    for item in fixture_chunks(corpus):
        source = item.source
        assert isinstance(source, PatientSource)
        evidence = evidence_for(source, scope_for(source.patient_id, source.tenant_id))
        locator = evidence.locator
        assert isinstance(locator, FhirLocator)
        reference: FhirReference = locator.reference
        resource = stored[(reference.resource_id, str(reference.version))]
        assert locator.json_pointer == "/content/0/attachment/data"
        assert resource["content"][0]["attachment"]["data"]
        assert evidence.source_version == reference.version
        assert evidence.source_sha256 == source.pointer.content_sha256
        checked += 1
    assert checked > 0


@given(
    st.lists(st.tuples(st.integers(0, 3), st.integers(1, 40)), max_size=14),
    st.integers(1, 6),
    st.integers(1, 120),
    st.one_of(st.none(), st.integers(1, 3)),
)
def test_the_budget_holds_and_every_chunk_is_used_or_reported(
    shape: list[tuple[int, int]], chunks: int, tokens: int, per_source: int | None
) -> None:
    ranked = [part(document(f"d.{d}"), f"p{i}", 0, size) for i, (d, size) in enumerate(shape)]
    config = ContextConfig(max_chunks=chunks, max_tokens=tokens, max_per_source=per_source)
    found = build_context(SCOPE, ranked, Siblings(), patient=PATIENT, config=config)
    used = names([p.item for p in found.passages])
    assert len(used) <= chunks
    assert found.token_count == sum(p.item.chunk.token_count for p in found.passages) <= tokens
    assert sorted(used + [o.chunk_id for o in found.omitted]) == sorted(names(ranked))
    assert [p.rank for p in found.passages] == sorted(p.rank for p in found.passages)
