"""Versioned metric definitions from the catalog of ADR-036."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite

from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require


class SubjectKind(StrEnum):
    """What one result describes."""

    CASE = "case"
    SET = "set"


class Direction(StrEnum):
    HIGHER = "higher"
    LOWER = "lower"


@dataclass(frozen=True, slots=True)
class MetricDefinition:
    """Meaning of one metric. Any change to a published definition needs a new version."""

    metric_id: str
    definition: str
    not_applicable_when: str | None
    subject: SubjectKind = SubjectKind.CASE
    direction: Direction = Direction.HIGHER
    version: int = 1
    unit: str = "proportion"
    minimum: float = 0.0
    maximum: float = 1.0
    owner: str = "h6-evalops"

    def __post_init__(self) -> None:
        texts = [self.metric_id, self.definition, self.unit, self.owner]
        if self.not_applicable_when is not None:
            texts.append(self.not_applicable_when)
        require(all(text.strip() for text in texts), "A metric has an empty field.")
        require(self.version >= 1, "A metric version starts at 1.")
        require(
            isfinite(self.minimum) and isfinite(self.maximum) and self.minimum < self.maximum,
            "A metric needs a finite range.",
        )


@dataclass(frozen=True, slots=True)
class MetricCatalog:
    """Every known version of every metric, so old results stay readable."""

    definitions: tuple[MetricDefinition, ...]
    _index: dict[tuple[str, int], MetricDefinition] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        index = {(d.metric_id, d.version): d for d in self.definitions}
        if len(index) != len(self.definitions):
            raise ValidationError("A metric version is defined twice.")
        object.__setattr__(self, "_index", index)

    def get(self, metric_id: str, version: int) -> MetricDefinition | None:
        return self._index.get((metric_id, version))


# A case with several queries has one score of these for each of them. The other metrics of a
# case read its draft, which answers the whole case, except the ones in ``SHARED_METRICS``.
QUERY_METRICS = frozenset(
    {"retrieval.recall_at_k", "retrieval.reciprocal_rank", "retrieval.ndcg_at_k"}
)

# These judge what was touched, ranked or delivered, and a search does that without any draft. Each
# query has its own score, beside the one of the whole case.
SHARED_METRICS = frozenset(
    {"scope.validity", "temporal.context_validity", "temporal.ranking_validity"}
)

_NO_RELEVANT = "The query has no relevant evidence"
_NO_LABEL = "The set has no label"

CATALOG = MetricCatalog(
    (
        MetricDefinition(
            "citation.validity",
            "Valid citations / emitted citations",
            "No citation was emitted",
        ),
        MetricDefinition(
            "scope.validity",
            "Items of the right tenant and patient / items checked",
            "There was no item to check",
        ),
        MetricDefinition(
            "temporal.validity",
            "Applicable revisions and evidence / those the output used",
            "The output used neither",
        ),
        MetricDefinition(
            "temporal.context_validity",
            "Context items valid at the date asked for / context items delivered",
            "No context was delivered",
        ),
        MetricDefinition(
            "temporal.ranking_validity",
            "Ranked items valid at the date asked for / items ranked",
            "The search ranked nothing",
        ),
        MetricDefinition(
            "temporal.policy_applicability",
            "Uses of the policy that governs the case / uses of a policy",
            "The output abstained and used no policy",
        ),
        MetricDefinition(
            "schema.validity",
            "1 if the raw output follows its schema, else 0",
            None,
        ),
        MetricDefinition(
            "abstention.missed",
            "1 if the candidate answered when it had to abstain, else 0",
            "The case has an answer",
            direction=Direction.LOWER,
        ),
        MetricDefinition(
            "abstention.needless",
            "1 if the candidate abstained when it could answer, else 0",
            "The case requires abstention",
            direction=Direction.LOWER,
        ),
        MetricDefinition(
            "retrieval.recall_at_k",
            "Relevant evidence found in the first K / relevant evidence",
            _NO_RELEVANT,
        ),
        MetricDefinition(
            "retrieval.reciprocal_rank",
            "1 / rank of the first relevant item, or 0 if none was found",
            _NO_RELEVANT,
        ),
        MetricDefinition(
            "retrieval.ndcg_at_k",
            "DCG of the first K / DCG of the ideal order",
            _NO_RELEVANT,
        ),
        MetricDefinition(
            "requirements.f1_macro",
            "Mean of the F1 of each status that has a label",
            _NO_LABEL,
            subject=SubjectKind.SET,
        ),
        MetricDefinition(
            "requirements.f1_micro",
            "F1 over the counts of all statuses together",
            _NO_LABEL,
            subject=SubjectKind.SET,
        ),
        MetricDefinition(
            "requirements.missing_recall",
            "MISSING found / MISSING labeled",
            "The set has no MISSING label",
            subject=SubjectKind.SET,
        ),
    )
)
