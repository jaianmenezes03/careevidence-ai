"""Grouped dataset splits and deterministic text similarity."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence, Set

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError

NEAR_DUPLICATE_THRESHOLD = 0.5
_SHINGLE_SIZE = 3
_WORD = re.compile(r"[^\W\d_]+")

type Groups = tuple[tuple[str, ...], ...]
type Shingles = Set[tuple[str, ...]]


def normalized_words(text: str) -> tuple[str, ...]:
    """Lowercase words only, so dates, numbers and layout cannot hide a duplicate."""
    return tuple(_WORD.findall(text.lower()))


def shingles(text: str) -> frozenset[tuple[str, ...]]:
    words = normalized_words(text)
    if len(words) < _SHINGLE_SIZE:
        return frozenset({words})
    return frozenset(words[i : i + _SHINGLE_SIZE] for i in range(len(words) - _SHINGLE_SIZE + 1))


def jaccard(left: Set[tuple[str, ...]], right: Set[tuple[str, ...]]) -> float:
    return len(left & right) / len(left | right)


def similarity(left: str, right: str) -> float:
    """Jaccard similarity of word trigrams, from 0.0 to 1.0."""
    return jaccard(shingles(left), shingles(right))


def similar_pairs(texts: Sequence[tuple[str, Shingles]]) -> Iterator[tuple[int, int, float]]:
    """Give the similarity of every two texts of different groups that share a word trigram.

    A text is a group and its trigrams. Pairs come in order, and a pair that is absent has a
    similarity of zero. Texts are reached through their trigrams, so the work grows with what
    they share and not with the square of their number.
    """
    holders: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for index, (group, own) in enumerate(texts):
        shared: Counter[int] = Counter()
        for shingle in own:
            shared.update(holders[shingle])
            holders[shingle].append(index)
        for other in sorted(shared):
            if texts[other][0] != group:
                common = shared[other]
                yield other, index, common / (len(own) + len(texts[other][1]) - common)


def group_patients(links: Mapping[str, Set[str]]) -> Groups:
    """Connect patients that share any link, directly or through other patients."""
    groups: list[tuple[set[str], set[str]]] = []
    for patient, keys in links.items():
        members, merged_keys = {patient}, set(keys)
        separate = []
        for group in groups:
            if group[1] & merged_keys:
                members |= group[0]
                merged_keys |= group[1]
            else:
                separate.append(group)
        groups = [*separate, (members, merged_keys)]
    return tuple(sorted(tuple(sorted(members)) for members, _ in groups))


def assign_splits(groups: Groups, targets: Mapping[DatasetSplit, int]) -> dict[str, DatasetSplit]:
    """Fill each split with whole groups, in order, until its patient target is met."""
    remaining = list(groups)
    assignment: dict[str, DatasetSplit] = {}
    for split, target in targets.items():
        filled = 0
        while filled < target and remaining:
            group = remaining.pop(0)
            assignment.update(dict.fromkeys(group, split))
            filled += len(group)
        if filled != target:
            raise ValidationError(f"Groups do not fit the {split.value} split target.")
    if remaining:
        raise ValidationError("Some groups were left without a split.")
    return assignment
