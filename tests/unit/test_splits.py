"""Grouped split assignment and text similarity primitives."""

from __future__ import annotations

from collections import Counter

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.splits import assign_splits, group_patients, similarity

TARGETS = {DatasetSplit.TRAIN: 2, DatasetSplit.TEST: 1}


@pytest.mark.unit
def test_shared_links_connect_patients_transitively() -> None:
    links = {"p1": {"a"}, "p2": {"a", "b"}, "p3": {"b"}, "p4": {"c"}}
    assert group_patients(links) == (("p1", "p2", "p3"), ("p4",))


@pytest.mark.unit
def test_groups_are_never_divided() -> None:
    assignment = assign_splits((("p1", "p2"), ("p3",)), TARGETS)
    assert assignment == {
        "p1": DatasetSplit.TRAIN,
        "p2": DatasetSplit.TRAIN,
        "p3": DatasetSplit.TEST,
    }
    assert Counter(assignment.values()) == TARGETS
    for groups in ((("p1", "p2", "p3"),), (("p1",), ("p2",)), (("p1",), ("p2", "p3"))):
        with pytest.raises(ValidationError):
            assign_splits(groups, TARGETS)


@pytest.mark.unit
def test_similarity_ignores_case_spacing_and_numbers() -> None:
    text = "The clinic issued this referral on 2026-05-01 for the patient."
    assert similarity(text, "the clinic  ISSUED this referral on 2025-01-31 for the patient") == 1.0
    assert similarity(text, "Completely different wording about something else entirely") == 0.0
    assert similarity("Hi", "hi") == 1.0
    assert similarity("Hi", "bye") == 0.0
