"""Tables of the case graph.

They have their own metadata until a migration creates them with row-level security (requests R4
and R5 of ``docs/plans/H45-STATE.md``). In the shared metadata, they would be a schema change
without a migration.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Dialect,
    ForeignKeyConstraint,
    MetaData,
    String,
    Table,
    Text,
    TypeDecorator,
)

graph_metadata = MetaData()


class UtcDateTime(TypeDecorator[datetime]):
    """Aware datetimes in UTC. SQLite drops the offset, so it is restored on read."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


CASE_KEY = ("tenant_id", "patient_id", "request_id", "as_of")

# One row for each graph. It keeps the request, which has no edge when it links to nothing.
case_graph_table = Table(
    "case_graph",
    graph_metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("patient_id", String(64), primary_key=True),
    Column("request_id", String(64), primary_key=True),
    Column("as_of", UtcDateTime, primary_key=True),
    Column("request_version", String(64), nullable=False),
    Column("request_system", Text, nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("request_recorded_at", UtcDateTime, nullable=False),
    Column("request_effective_at", UtcDateTime, nullable=True),
)

# target_version is the version written in the source. The held_* columns describe the target
# record of the same case, and are empty when the case does not hold it.
graph_edge_table = Table(
    "graph_edge",
    graph_metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("patient_id", String(64), primary_key=True),
    Column("request_id", String(64), primary_key=True),
    Column("as_of", UtcDateTime, primary_key=True),
    Column("edge_id", String(64), primary_key=True),
    Column("kind", String(32), nullable=False),
    Column("source_type", String(32), nullable=False),
    Column("source_id", String(64), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("source_system", Text, nullable=False),
    Column("source_sha256", String(64), nullable=False),
    Column("source_recorded_at", UtcDateTime, nullable=False),
    Column("source_effective_at", UtcDateTime, nullable=True),
    Column("target_type", String(32), nullable=False),
    Column("target_id", String(64), nullable=False),
    Column("target_version", String(64), nullable=True),
    Column("held_version", String(64), nullable=True),
    Column("held_system", Text, nullable=True),
    Column("held_sha256", String(64), nullable=True),
    Column("held_recorded_at", UtcDateTime, nullable=True),
    Column("held_effective_at", UtcDateTime, nullable=True),
    Column("derivation_version", Text, nullable=False),
    ForeignKeyConstraint(
        CASE_KEY, [f"case_graph.{name}" for name in CASE_KEY], name="fk_graph_edge_case_graph"
    ),
    CheckConstraint(
        "(held_version IS NULL) = (held_system IS NULL)"
        " AND (held_version IS NULL) = (held_sha256 IS NULL)"
        " AND (held_version IS NULL) = (held_recorded_at IS NULL)"
        " AND (held_version IS NOT NULL OR held_effective_at IS NULL)",
        name="ck_graph_edge_held",
    ),
)
