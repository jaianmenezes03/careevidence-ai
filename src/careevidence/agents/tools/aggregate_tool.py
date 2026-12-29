"""Counts from a closed list of queries, over the patients assigned to the caller (decision D5)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Protocol

from pydantic import AwareDatetime, Field

from careevidence.agents.policy.budget import CallLimits
from careevidence.agents.tools.definition import (
    ToolContext,
    ToolDefinition,
    ToolInput,
    ToolOutput,
    _Strict,
)
from careevidence.domain.entities import PATIENT_READING_ROLES


class AggregateMetric(StrEnum):
    """Every query that exists. There is no free-form SQL (ADR-019)."""

    CASES_BY_POLICY = "cases_by_policy"
    RUNS_BY_STATUS = "runs_by_status"


@dataclass(frozen=True, slots=True)
class AggregateScope:
    """Whose records count. It comes from the gateway, never from the model."""

    tenant_id: str
    patient_ids: frozenset[str]


class AggregateReader(Protocol):
    """Counts by group, ordered by group. A group with no records is left out."""

    def count(
        self,
        scope: AggregateScope,
        metric: AggregateMetric,
        created_from: datetime | None,
        created_before: datetime | None,
    ) -> tuple[tuple[str, int], ...]: ...


class AggregateMetricsInput(ToolInput):
    """The interval includes its start and not its end. Null means no limit on that side."""

    metric: AggregateMetric
    created_from: AwareDatetime | None
    created_before: AwareDatetime | None


class Group(_Strict):
    name: str
    count: Annotated[int, Field(ge=1)]


class AggregateMetricsOutput(ToolOutput):
    metric: AggregateMetric
    counted: Literal["assigned_patients_only"]  # so it is never read as a total of the tenant
    groups: tuple[Group, ...]

    @property
    def record_count(self) -> int:
        return len(self.groups)


class GetAggregateMetrics:
    definition = ToolDefinition(
        name="get_aggregate_metrics",
        version="1",
        description="Count cases by fictional policy or runs by status, by creation date. It"
        " covers only the patients assigned to the caller, not the whole organization.",
        roles=PATIENT_READING_ROLES,
        limits=CallLimits(records=50, bytes=16_384, seconds=10),
        input_type=AggregateMetricsInput,
        output_type=AggregateMetricsOutput,
    )

    def __init__(self, aggregates: AggregateReader) -> None:
        self._aggregates = aggregates

    def run(self, context: ToolContext, arguments: AggregateMetricsInput) -> AggregateMetricsOutput:
        groups = self._aggregates.count(
            AggregateScope(context.scope.tenant_id, context.assigned_patient_ids),
            arguments.metric,
            arguments.created_from,
            arguments.created_before,
        )
        return AggregateMetricsOutput(
            metric=arguments.metric,
            counted="assigned_patients_only",
            groups=tuple(Group(name=name, count=count) for name, count in groups),
        )
