"""Withdrawn documents and the reason a version failed.

Revision ID: 0005_document_tombstones
Revises: 0004_case_graph
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_document_tombstones"
down_revision: str | None = "0004_case_graph"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("document", sa.Column("tombstoned_at", sa.DateTime(timezone=True), nullable=True))
    # Written by hand because SQLite cannot add a constraint to a table that exists, only a
    # column that brings its own. Versions that failed before this migration have no reason.
    op.execute(
        "ALTER TABLE document_version ADD COLUMN failure_reason VARCHAR(32)"
        " CONSTRAINT ck_document_version_failure"
        " CHECK (failure_reason IS NULL OR state = 'FAILED')"
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("GRANT UPDATE (tombstoned_at) ON document TO careevidence_app")
        op.execute("GRANT UPDATE (failure_reason) ON document_version TO careevidence_app")


def downgrade() -> None:
    """Remove the columns with their grants and check. Withdrawn documents become current again."""
    op.drop_column("document_version", "failure_reason")
    op.drop_column("document", "tombstoned_at")
