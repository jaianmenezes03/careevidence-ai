"""Ingestion runs, the index of pending outbox events and the dispatcher role.

Revision ID: 0003_ingestion_runs
Revises: 0002_h2_documents
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_ingestion_runs"
down_revision: str | None = "0002_h2_documents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PENDING = sa.text("published_at IS NULL")
_ACTIVE = "status IN ('REQUESTED', 'RUNNING')"
_ROLE = "careevidence_dispatcher"


def upgrade() -> None:
    op.create_index(
        "ix_outbox_event_pending",
        "outbox_event",
        ["event_type", "created_at", "event_id"],
        postgresql_where=_PENDING,
        sqlite_where=_PENDING,
    )
    op.create_table(
        "ingestion_run",
        sa.Column("run_id", sa.String(64), primary_key=True),
        sa.Column(
            "event_id", sa.String(64), sa.ForeignKey("outbox_event.event_id"), nullable=False
        ),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("document_id", sa.String(64), nullable=False),
        sa.Column("version_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_id", "version_id"],
            [
                "document_version.tenant_id",
                "document_version.document_id",
                "document_version.version_id",
            ],
            name="fk_ingestion_run_version",
        ),
        sa.UniqueConstraint("event_id", name="uq_ingestion_run_event"),
        sa.CheckConstraint(
            "status IN ('REQUESTED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELED')",
            name="ck_ingestion_run_status",
        ),
        sa.CheckConstraint(
            f"(finished_at IS NULL) = ({_ACTIVE})", name="ck_ingestion_run_finished"
        ),
    )
    op.create_index(
        "uq_ingestion_run_active",
        "ingestion_run",
        ["tenant_id", "document_id", "version_id"],
        unique=True,
        postgresql_where=sa.text(_ACTIVE),
        sqlite_where=sa.text(_ACTIVE),
    )
    if op.get_bind().dialect.name == "postgresql":
        # The role is shared by the whole server, so it may exist. It never gets a password here.
        op.execute(
            "DO $$ BEGIN"
            " IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careevidence_dispatcher') THEN"
            " CREATE ROLE careevidence_dispatcher NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
            " END IF; END $$"
        )
        op.execute(f"GRANT SELECT, UPDATE (published_at) ON outbox_event TO {_ROLE}")
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE (status, finished_at) ON ingestion_run TO {_ROLE}"
        )


def downgrade() -> None:
    """Remove the table. The role stays, because other databases of the server may use it."""
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"REVOKE SELECT, UPDATE (published_at) ON outbox_event FROM {_ROLE}")
    op.drop_index("uq_ingestion_run_active", table_name="ingestion_run")
    op.drop_table("ingestion_run")
    op.drop_index("ix_outbox_event_pending", table_name="outbox_event")
