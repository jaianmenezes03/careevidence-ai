"""Case graph tables with row-level security.

Revision ID: 0004_case_graph
Revises: 0003_ingestion_runs
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_case_graph"
down_revision: str | None = "0003_ingestion_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CASE_KEY = ("tenant_id", "patient_id", "request_id", "as_of")

# A setting that was never made is NULL, and one that ended with its transaction is ''.
_POLICY = (
    "tenant_id = NULLIF(current_setting('careevidence.tenant_id', true), '')"
    " AND patient_id = NULLIF(current_setting('careevidence.patient_id', true), '')"
)


def upgrade() -> None:
    op.create_table(
        "case_graph",
        sa.Column("tenant_id", sa.String(64), sa.ForeignKey("tenant.tenant_id"), primary_key=True),
        sa.Column("patient_id", sa.String(64), primary_key=True),
        sa.Column("request_id", sa.String(64), primary_key=True),
        sa.Column("as_of", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("request_version", sa.String(64), nullable=False),
        sa.Column("request_system", sa.Text, nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("request_recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_effective_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "graph_edge",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("patient_id", sa.String(64), primary_key=True),
        sa.Column("request_id", sa.String(64), primary_key=True),
        sa.Column("as_of", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("edge_id", sa.String(64), primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("source_system", sa.Text, nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("source_recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=False),
        sa.Column("target_version", sa.String(64), nullable=True),
        sa.Column("held_version", sa.String(64), nullable=True),
        sa.Column("held_system", sa.Text, nullable=True),
        sa.Column("held_sha256", sa.String(64), nullable=True),
        sa.Column("held_recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("held_effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("derivation_version", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(
            _CASE_KEY, [f"case_graph.{name}" for name in _CASE_KEY], name="fk_graph_edge_case_graph"
        ),
        sa.CheckConstraint(
            "(held_version IS NULL) = (held_system IS NULL)"
            " AND (held_version IS NULL) = (held_sha256 IS NULL)"
            " AND (held_version IS NULL) = (held_recorded_at IS NULL)"
            " AND (held_version IS NOT NULL OR held_effective_at IS NULL)",
            name="ck_graph_edge_held",
        ),
    )
    if op.get_bind().dialect.name == "postgresql":
        for table in ("case_graph", "graph_edge"):
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"CREATE POLICY patient_scope ON {table} FOR ALL"
                f" USING ({_POLICY}) WITH CHECK ({_POLICY})"
            )
            # A rebuild replaces the whole graph, which is derived, so DELETE is allowed here.
            op.execute(f"GRANT SELECT, INSERT, DELETE ON {table} TO careevidence_app")


def downgrade() -> None:
    """Remove the graphs. They are derived and can be built again."""
    op.drop_table("graph_edge")
    op.drop_table("case_graph")
