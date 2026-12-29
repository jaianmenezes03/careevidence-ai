"""Named counts over the case tables. Each metric is one fixed query with bound values.

These tables have no row-level security until H5 (ADR-010), so the filters here are the only
isolation in the database.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from sqlalchemy import Column, Engine, and_, func, select
from sqlalchemy.exc import DBAPIError

from careevidence.adapters.db import case_run_table, case_table
from careevidence.agents.tools.aggregate_tool import AggregateMetric, AggregateScope
from careevidence.domain.errors import UpstreamUnavailableError

_case = case_table.c
_run = case_run_table.c

# The column to group by and the date that places a record in time.
_METRICS: Mapping[AggregateMetric, tuple[Column[str], Column[datetime]]] = {
    AggregateMetric.CASES_BY_POLICY: (_case.policy_family, _case.created_at),
    AggregateMetric.RUNS_BY_STATUS: (_run.status, _run.created_at),
}


class SqlAggregateReader:
    """Implements ``AggregateReader``."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def count(
        self,
        scope: AggregateScope,
        metric: AggregateMetric,
        created_from: datetime | None,
        created_before: datetime | None,
    ) -> tuple[tuple[str, int], ...]:
        group, created_at = _METRICS[metric]
        query = (
            select(group, func.count())
            .where(
                _case.tenant_id == scope.tenant_id,
                _case.patient_id.in_(sorted(scope.patient_ids)),
            )
            .group_by(group)
            .order_by(group)
        )
        if group.table is case_run_table:
            # A run holds its own tenant. One that disagrees with its case is not counted.
            same_case = and_(_run.case_id == _case.case_id, _run.tenant_id == _case.tenant_id)
            query = query.select_from(case_table.join(case_run_table, same_case))
        # SQLite keeps no offset, so both sides of the comparison are in UTC.
        if created_from is not None:
            query = query.where(created_at >= created_from.astimezone(UTC))
        if created_before is not None:
            query = query.where(created_at < created_before.astimezone(UTC))
        try:
            with self._engine.connect() as connection:
                return tuple((name, total) for name, total in connection.execute(query))
        except DBAPIError:
            raise UpstreamUnavailableError from None
