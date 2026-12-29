"""H2 document tables, row-level security and outbox projection versions.

Revision ID: 0002_h2_documents
Revises: 0001_h0_foundation
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_h2_documents"
down_revision: str | None = "0001_h0_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VERSION_KEY = ["tenant_id", "patient_id", "document_id", "version_id"]
_VERSION_TARGET = [f"document_version.{column}" for column in _VERSION_KEY]

# What the application may do. Stored content is immutable, so there is no DELETE, and UPDATE
# covers only the columns that move forward.
_GRANTS = {
    "document": "SELECT, INSERT, UPDATE (projection_version)",
    "document_version": "SELECT, INSERT, UPDATE (state, parser_version, pages_json)",
    "document_block": "SELECT, INSERT",
    "document_chunk": "SELECT, INSERT",
    "evidence_reference": "SELECT, INSERT",
}

# A setting that was never made is NULL, and one that ended with its transaction is ''.
_POLICY = (
    "tenant_id = NULLIF(current_setting('careevidence.tenant_id', true), '')"
    " AND patient_id = NULLIF(current_setting('careevidence.patient_id', true), '')"
)


def upgrade() -> None:
    op.add_column(
        "outbox_event",
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("outbox_event", sa.Column("projection_version", sa.Integer(), nullable=True))
    op.create_index(
        "uq_outbox_event_projection_version",
        "outbox_event",
        ["tenant_id", "aggregate_id", "projection_version"],
        unique=True,
    )

    op.create_table(
        "document",
        sa.Column("tenant_id", sa.String(64), sa.ForeignKey("tenant.tenant_id"), primary_key=True),
        sa.Column("document_id", sa.String(64), primary_key=True),
        sa.Column("patient_id", sa.String(64), nullable=False),
        sa.Column("projection_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "patient_id", "document_id", name="uq_document_patient"),
    )

    op.create_table(
        "document_version",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("document_id", sa.String(64), primary_key=True),
        sa.Column("version_id", sa.String(64), primary_key=True),
        sa.Column("patient_id", sa.String(64), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("media_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes", sa.String(64), nullable=True),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("parser_version", sa.Text(), nullable=True),
        sa.Column("pages_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "patient_id", "document_id"],
            ["document.tenant_id", "document.patient_id", "document.document_id"],
            name="fk_document_version_document",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "patient_id", "document_id", "supersedes"],
            _VERSION_TARGET,
            name="fk_document_version_supersedes",
        ),
        sa.UniqueConstraint(*_VERSION_KEY, name="uq_document_version_patient"),
        sa.UniqueConstraint(
            "tenant_id",
            "patient_id",
            "document_id",
            "content_sha256",
            name="uq_document_version_content",
        ),
        sa.UniqueConstraint(*_VERSION_KEY, "content_sha256", name="uq_document_version_source"),
        sa.CheckConstraint(
            "state IN ('INCOMPLETE', 'UNEMBEDDED', 'FAILED', 'READY')",
            name="ck_document_version_state",
        ),
        sa.CheckConstraint(
            "(parser_version IS NULL) = (pages_json IS NULL)", name="ck_document_version_parsed"
        ),
    )
    op.create_index(
        "ix_document_version_content",
        "document_version",
        ["tenant_id", "patient_id", "content_sha256"],
    )

    op.create_table(
        "document_block",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("document_id", sa.String(64), primary_key=True),
        sa.Column("version_id", sa.String(64), primary_key=True),
        sa.Column("block_id", sa.String(64), primary_key=True),
        sa.Column("patient_id", sa.String(64), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("x0", sa.Double(), nullable=False),
        sa.Column("y0", sa.Double(), nullable=False),
        sa.Column("x1", sa.Double(), nullable=False),
        sa.Column("y1", sa.Double(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("cells_json", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Double(), nullable=True),
        sa.ForeignKeyConstraint(_VERSION_KEY, _VERSION_TARGET, name="fk_document_block_version"),
        sa.UniqueConstraint(
            "tenant_id", "document_id", "version_id", "position", name="uq_document_block_position"
        ),
    )

    op.create_table(
        "document_chunk",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("document_id", sa.String(64), primary_key=True),
        sa.Column("version_id", sa.String(64), primary_key=True),
        sa.Column("chunk_id", sa.String(64), primary_key=True),
        sa.Column("patient_id", sa.String(64), nullable=False),
        sa.Column("parent_id", sa.String(64), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("sources_json", sa.Text(), nullable=True),
        sa.Column("chunk_hash", sa.String(64), nullable=True),
        sa.Column("splitter_version", sa.Text(), nullable=True),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(_VERSION_KEY, _VERSION_TARGET, name="fk_document_chunk_version"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_id", "version_id", "parent_id"],
            [
                "document_chunk.tenant_id",
                "document_chunk.document_id",
                "document_chunk.version_id",
                "document_chunk.chunk_id",
            ],
            name="fk_document_chunk_parent",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "document_id",
            "version_id",
            "parent_id",
            "position",
            name="uq_document_chunk_position",
        ),
        sa.CheckConstraint(
            "(parent_id IS NULL) = (title IS NOT NULL)"
            " AND (parent_id IS NULL) = (sources_json IS NULL)"
            " AND (parent_id IS NULL) = (chunk_hash IS NULL)"
            " AND (parent_id IS NULL) = (splitter_version IS NULL)"
            " AND (parent_id IS NULL) = (token_count IS NULL)",
            name="ck_document_chunk_shape",
        ),
    )

    op.create_table(
        "evidence_reference",
        sa.Column("tenant_id", sa.String(64), sa.ForeignKey("tenant.tenant_id"), primary_key=True),
        sa.Column("evidence_id", sa.String(64), primary_key=True),
        sa.Column("patient_id", sa.String(64), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("source_version", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("locator_kind", sa.String(16), nullable=False),
        sa.Column("locator_json", sa.Text(), nullable=False),
        sa.Column("document_id", sa.String(64), nullable=True),
        sa.Column("version_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            [*_VERSION_KEY, "source_sha256"],
            [*_VERSION_TARGET, "document_version.content_sha256"],
            name="fk_evidence_reference_version",
        ),
        sa.CheckConstraint(
            "(locator_kind = 'page' AND document_id IS NOT NULL AND version_id IS NOT NULL"
            " AND document_id = source_id AND version_id = source_version)"
            " OR (locator_kind IN ('fhir', 'policy') AND document_id IS NULL AND version_id IS NULL)",
            name="ck_evidence_reference_source",
        ),
    )
    op.create_index("ix_evidence_reference_version", "evidence_reference", _VERSION_KEY)

    if op.get_bind().dialect.name == "postgresql":
        _secure_patient_tables()


def _secure_patient_tables() -> None:
    """Row-level security for reads and writes, plus the grants of the application role."""
    # The role is shared by the whole server, so it may exist. It never gets a password here.
    op.execute(
        "DO $$ BEGIN"
        " IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careevidence_app') THEN"
        " CREATE ROLE careevidence_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
        " END IF; END $$"
    )
    for table, privileges in _GRANTS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY patient_scope ON {table} FOR ALL"
            f" USING ({_POLICY}) WITH CHECK ({_POLICY})"
        )
        op.execute(f"GRANT {privileges} ON {table} TO careevidence_app")
    op.execute("GRANT INSERT ON outbox_event TO careevidence_app")


def downgrade() -> None:
    """Remove the tables. The role stays, because other databases of the server may use it."""
    if op.get_bind().dialect.name == "postgresql":
        op.execute("REVOKE INSERT ON outbox_event FROM careevidence_app")
    op.drop_index("ix_evidence_reference_version", table_name="evidence_reference")
    op.drop_table("evidence_reference")
    op.drop_table("document_chunk")
    op.drop_table("document_block")
    op.drop_index("ix_document_version_content", table_name="document_version")
    op.drop_table("document_version")
    op.drop_table("document")
    op.drop_index("uq_outbox_event_projection_version", table_name="outbox_event")
    op.drop_column("outbox_event", "projection_version")
    op.drop_column("outbox_event", "schema_version")
