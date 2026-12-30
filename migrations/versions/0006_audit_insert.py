"""Let the application append access audit events, and nothing else.

Revision ID: 0006_audit_insert
Revises: 0005_document_tombstones
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0006_audit_insert"
down_revision: str | None = "0005_document_tombstones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("GRANT INSERT ON audit_event TO careevidence_app")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("REVOKE INSERT ON audit_event FROM careevidence_app")
