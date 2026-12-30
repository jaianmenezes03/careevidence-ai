"""Release gates as versioned data, read from ``evals/gates/`` (ADR-038)."""

from __future__ import annotations

import json
from collections.abc import Hashable
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import Field, model_validator
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import Name, Record
from careevidence.evaluation.identity import canonical_sha256
from careevidence.evaluation.metrics import CATALOG, QUERY_METRICS, MetricDefinition
from careevidence.evaluation.queries import CountsQueries


class Severity(StrEnum):
    """A hard gate accepts no error at all. A quality gate accepts a mean."""

    HARD = "hard"
    QUALITY = "quality"


class Rule(StrEnum):
    """What the scores of one metric must reach."""

    PERFECT = "perfect"  # every score is the best one the metric can give
    MEAN = "mean"  # the mean reaches the threshold, in the direction of the metric
    REPORT = "report"  # the metric must be measured, whatever its value


class PolicyStatus(StrEnum):
    PROVISIONAL = "provisional"
    FROZEN = "frozen"


class Check(CountsQueries):
    """One metric, the exact scorer that must have produced it, and what it must reach.

    ``queries`` limits the check to some queries of each case.
    """

    metric_id: Name
    metric_version: Annotated[int, Field(ge=1)]
    scorer_version: Name
    scorer_config: dict[str, str | int] = Field(default_factory=dict)
    rule: Rule
    threshold: float | None = None
    minimum_scored: Annotated[int, Field(ge=1)]

    @property
    def definition(self) -> MetricDefinition:
        definition = CATALOG.get(self.metric_id, self.metric_version)
        if definition is None:
            raise ValueError("the metric version is not in the catalog")
        return definition

    @model_validator(mode="after")
    def _check(self) -> Self:
        definition = self.definition
        if (self.threshold is not None) != (self.rule is Rule.MEAN):
            raise ValueError("a threshold is required for a mean, and only for it")
        if self.threshold is not None and not (
            definition.minimum <= self.threshold <= definition.maximum
        ):
            raise ValueError("the threshold is outside the metric range")
        if self.queries is not None and self.metric_id not in QUERY_METRICS:
            raise ValueError("only a metric scored by query can choose its queries")
        return self


class Gate(Record):
    """Checks that must all pass, and what nothing measures yet."""

    gate_id: Annotated[str, Field(pattern=r"^G-[A-Z]+$")]
    severity: Severity
    required: bool
    checks: tuple[Check, ...] = ()
    not_covered: tuple[Name, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.severity is Severity.HARD:
            if not self.required:
                raise ValueError("a hard gate is always required")
            if any(check.rule is not Rule.PERFECT for check in self.checks):
                raise ValueError("a hard gate accepts only perfect scores, never a mean")
        if not self.not_covered and all(check.rule is Rule.REPORT for check in self.checks):
            raise ValueError("a gate that decides nothing must say what is not covered")
        return self


class GatePolicy(Record):
    """Every release gate, with the version that a decision names."""

    schema_version: Literal[1]
    policy_id: Name
    version: Annotated[int, Field(ge=1)]
    status: PolicyStatus
    release_split: DatasetSplit
    gates: Annotated[tuple[Gate, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if len({gate.gate_id for gate in self.gates}) != len(self.gates):
            raise ValueError("a gate is defined twice")
        if not any(gate.required for gate in self.gates):
            raise ValueError("a policy without a required gate would approve anything")
        return self

    def sha256(self) -> str:
        """Hash the meaning of the policy. Comments and layout do not change it."""
        return canonical_sha256(self.model_dump(mode="json"))


class _UniqueKeyLoader(yaml.SafeLoader):
    """PyYAML keeps the last of two equal keys, which could hide the real threshold."""

    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Hashable, object]:
        keys = [self.construct_object(key, deep=True) for key, _ in node.value]
        if any(key in keys[:index] for index, key in enumerate(keys)):
            raise yaml.constructor.ConstructorError(None, None, "duplicate key", node.start_mark)
        return super().construct_mapping(node, deep=deep)


def load_policy(path: Path) -> GatePolicy:
    """Read a policy, or fail with the place of the first error."""
    try:
        content = _UniqueKeyLoader(path.read_bytes()).get_single_data()
        return GatePolicy.model_validate_json(json.dumps(content, allow_nan=False))
    except PydanticValidationError as error:
        first = error.errors(include_input=False, include_url=False)[0]
        place = "/".join(map(str, first["loc"])) or "policy"
        raise ValidationError(f"Invalid gate policy at {place}: {first['msg']}.") from None
    except (yaml.YAMLError, TypeError, ValueError, RecursionError) as error:
        raise ValidationError(f"The gate policy is not readable: {type(error).__name__}.") from None
