"""Rank fusion against values worked out by hand."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.retrieval.contracts import Hit, IndexedChunk, Leg, LegResult, SearchQuery
from careevidence.retrieval.fusion import fuse
from careevidence.retrieval.scope import PatientSearchScope, PatientSource, Visibility
from tests.retrieval.builders import indexed, pointer

NOW = datetime(2026, 6, 1, tzinfo=UTC)
SCOPE = PatientSearchScope(FhirScope("actor", "tenant_a", "patient_1"), NOW)
QUERY = SearchQuery("signed referral")
SOURCE = PatientSource("tenant_a", "patient_1", pointer("doc.1", 1, NOW, NOW), "letter")


def ranked(leg: Leg, *names: str, source: PatientSource = SOURCE) -> LegResult:
    hits = tuple(Hit(indexed(n, source), float(-i)) for i, n in enumerate(names))
    return LegResult(SCOPE, QUERY, leg, "test", "index_1", hits)


def test_scores_and_order_match_hand_computed_values() -> None:
    lexical = ranked(Leg.LEXICAL, "a", "b", "c")
    dense = ranked(Leg.DENSE, "c", "a", "d")
    found = fuse([lexical, dense], limit=10, rank_constant=1)
    # a = 1/2 + 1/3, c = 1/4 + 1/2, b = 1/3, d = 1/4
    assert [(c.item.chunk.chunk_id, c.fused_score, c.rank) for c in found] == [
        ("a", float(Fraction(5, 6)), 1),
        ("c", 0.75, 2),
        ("b", float(Fraction(1, 3)), 3),
        ("d", 0.25, 4),
    ]
    assert [(p.leg, p.rank) for p in found[1].placements] == [(Leg.DENSE, 1), (Leg.LEXICAL, 3)]


def test_default_rank_constant_is_sixty() -> None:
    assert fuse([ranked(Leg.LEXICAL, "a")], limit=1)[0].fused_score == float(Fraction(1, 61))


def test_ties_use_best_rank_then_chunk_id() -> None:
    # With constant 2: z and y have 1/3 each; q has 1/6 + 1/6 = 1/3 from two fourth places.
    lexical = ranked(Leg.LEXICAL, "z", "l2", "l3", "q")
    dense = ranked(Leg.DENSE, "y", "d2", "d3", "q")
    found = fuse([lexical, dense], limit=3, rank_constant=2)
    assert [c.item.chunk.chunk_id for c in found] == ["y", "z", "q"]


def test_limit_applies_after_fusion() -> None:
    lexical = ranked(Leg.LEXICAL, "a", "b", "both")
    dense = ranked(Leg.DENSE, "c", "d", "both")
    assert [c.item.chunk.chunk_id for c in fuse([lexical, dense], limit=1)] == ["both"]


@given(
    st.lists(st.sampled_from("abcdefgh"), unique=True),
    st.lists(st.sampled_from("abcdefgh"), unique=True),
    st.integers(1, 100),
)
def test_fusion_loses_nothing_and_ignores_leg_order(
    left: list[str], right: list[str], constant: int
) -> None:
    legs = [ranked(Leg.LEXICAL, *left), ranked(Leg.DENSE, *right)]
    found = fuse(legs, limit=100, rank_constant=constant)
    names = [c.item.chunk.chunk_id for c in found]
    assert sorted(names) == sorted({*left, *right})
    assert [c.rank for c in found] == list(range(1, len(found) + 1))
    assert found == fuse(legs[::-1], limit=100, rank_constant=constant)


def test_no_legs_and_no_hits_give_no_candidates() -> None:
    assert fuse([], limit=5) == ()
    assert fuse([ranked(Leg.LEXICAL)], limit=5) == ()


def test_unknown_effective_date_stays_flagged() -> None:
    undated = replace(SOURCE, pointer=pointer("doc.1", 1, NOW, None))
    found = fuse([ranked(Leg.LEXICAL, "a", source=undated)], limit=1)
    assert found[0].visibility is Visibility.UNDATED


@pytest.mark.parametrize(
    "change",
    [
        {"index_version": "index_2"},
        {"backend": "other"},
        {"query": SearchQuery("another question")},
        {"scope": replace(SCOPE, as_of=datetime(2026, 7, 1, tzinfo=UTC))},
        {"leg": Leg.LEXICAL},
    ],
)
def test_legs_of_different_searches_are_refused(change: dict[str, object]) -> None:
    other = replace(ranked(Leg.DENSE, "b"), **change)
    with pytest.raises(ValidationError):
        fuse([ranked(Leg.LEXICAL, "a"), other], limit=5)


def test_same_chunk_with_different_content_is_refused() -> None:
    changed: IndexedChunk = indexed("a", SOURCE, text="other text")
    dense = replace(ranked(Leg.DENSE), hits=(Hit(changed, 1.0),))
    with pytest.raises(ValidationError):
        fuse([ranked(Leg.LEXICAL, "a"), dense], limit=5)


@pytest.mark.parametrize(("limit", "constant"), [(0, 60), (5, 0)])
def test_invalid_parameters_are_refused(limit: int, constant: int) -> None:
    with pytest.raises(ValidationError):
        fuse([ranked(Leg.LEXICAL, "a")], limit=limit, rank_constant=constant)
