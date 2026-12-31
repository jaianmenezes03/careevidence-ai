"""Link access audit events to a run, and let the application read the events of one run.

Revision ID: 0008_audit_run
Revises: 0007_projections
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_audit_run"
down_revision: str | None = "0007_projections"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX = "ix_audit_event_run"
# A setting that was never made is NULL, and one that ended with its transaction is ''. An event
# without a run matches no setting, so the application never reads it.
_ONE_RUN = (
    "tenant_id = NULLIF(current_setting('careevidence.tenant_id', true), '')"
    " AND run_id = NULLIF(current_setting('careevidence.run_id', true), '')"
)


def upgrade() -> None:
    # No foreign key: until H5 the runs live only in the memory of the API.
    op.add_column("audit_event", sa.Column("run_id", sa.String(64), nullable=True))
    op.create_index(_INDEX, "audit_event", ["tenant_id", "run_id", "created_at", "audit_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE audit_event ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE audit_event FORCE ROW LEVEL SECURITY")
        op.execute("CREATE POLICY audit_append ON audit_event FOR INSERT WITH CHECK (true)")
        op.execute(f"CREATE POLICY audit_of_one_run ON audit_event FOR SELECT USING ({_ONE_RUN})")
        op.execute("GRANT SELECT ON audit_event TO careevidence_app")


def downgrade() -> None:
    """Remove the link and the permission. The events stay."""
    if op.get_bind().dialect.name == "postgresql":
        op.execute("REVOKE SELECT ON audit_event FROM careevidence_app")
        op.execute("DROP POLICY audit_of_one_run ON audit_event")
        op.execute("DROP POLICY audit_append ON audit_event")
        op.execute("ALTER TABLE audit_event NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE audit_event DISABLE ROW LEVEL SECURITY")
    op.drop_index(_INDEX, "audit_event")
    op.drop_column("audit_event", "run_id")
