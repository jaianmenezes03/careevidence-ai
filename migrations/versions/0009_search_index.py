"""The pgvector extension and the search tables that a PostgreSQL retriever reads (ADR-021).

Revision ID: 0009_search_index
Revises: 0008_audit_run
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from careevidence.adapters.db import Vector

revision: str = "0009_search_index"
down_revision: str | None = "0008_audit_run"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The application builds and reads an index. Cleaning one needs the login that owns the tables.
_GRANTS = {
    "search_index": "SELECT, INSERT, UPDATE (mark)",
    "search_patient_chunk": "SELECT, INSERT, UPDATE (superseded_at)",
    "search_policy_chunk": "SELECT, INSERT",
}
_POLICY = (
    "tenant_id = NULLIF(current_setting('careevidence.tenant_id', true), '')"
    " AND patient_id = NULLIF(current_setting('careevidence.patient_id', true), '')"
)


def _chunk_columns() -> list[sa.Column[object]]:
    return [
        sa.Column("parent_id", sa.String(64), nullable=False),
        sa.Column("sibling_order", sa.Integer, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("sources_json", sa.Text, nullable=False),
        sa.Column("chunk_hash", sa.String(64), nullable=False),
        sa.Column("splitter_version", sa.Text, nullable=False),
        sa.Column("token_count", sa.Integer, nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("embedding", Vector().with_variant(sa.Text(), "sqlite"), nullable=False),
    ]


def upgrade() -> None:
    postgresql = op.get_bind().dialect.name == "postgresql"
    if postgresql:
        # Only a superuser can create it. Another login needs an administrator to do it first.
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "search_index",
        sa.Column("index_name", sa.String(100), primary_key=True),
        sa.Column("alias", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("schema_version", sa.Integer, nullable=False),
        sa.Column("model_id", sa.Text, nullable=False),
        sa.Column("dimension", sa.Integer, nullable=False),
        sa.Column("manifest_json", sa.Text, nullable=False),
        sa.Column("mark", sa.String(16), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('patient', 'policy')", name="ck_search_index_kind"),
        sa.CheckConstraint("mark IN ('live', 'previous')", name="ck_search_index_mark"),
        sa.UniqueConstraint("alias", "mark", name="uq_search_index_mark"),
    )
    op.create_table(
        "search_patient_chunk",
        sa.Column(
            "index_name",
            sa.String(100),
            sa.ForeignKey("search_index.index_name"),
            primary_key=True,
        ),
        sa.Column("tenant_id", sa.String(64), sa.ForeignKey("tenant.tenant_id"), primary_key=True),
        sa.Column("patient_id", sa.String(64), primary_key=True),
        sa.Column("chunk_id", sa.String(64), primary_key=True),
        *_chunk_columns(),
        sa.Column("reference", sa.Text, nullable=False),
        sa.Column("source_system", sa.Text, nullable=False),
        sa.Column("document_type", sa.Text, nullable=False),
        sa.Column("encounters", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "search_policy_chunk",
        sa.Column(
            "index_name",
            sa.String(100),
            sa.ForeignKey("search_index.index_name"),
            primary_key=True,
        ),
        sa.Column("chunk_id", sa.String(64), primary_key=True),
        *_chunk_columns(),
        sa.Column("policy_id", sa.String(128), nullable=False),
        sa.Column("revision", sa.Text, nullable=False),
        sa.Column("section", sa.Text, nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
    )
    if postgresql:
        table = "search_patient_chunk"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY patient_scope ON {table} FOR ALL"
            f" USING ({_POLICY}) WITH CHECK ({_POLICY})"
        )
        for name, privileges in _GRANTS.items():
            op.execute(f"GRANT {privileges} ON {name} TO careevidence_app")


def downgrade() -> None:
    """Remove the indexes, which are copies. The extension stays: it may be older than this."""
    op.drop_table("search_policy_chunk")
    op.drop_table("search_patient_chunk")
    op.drop_table("search_index")
