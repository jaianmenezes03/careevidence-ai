"""Derived projections of patient data, and the events that each backend applied.

Revision ID: 0007_projections
Revises: 0006_audit_insert
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0007_projections"
down_revision: str | None = "0006_audit_insert"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# A projection is a copy, so its records can be deleted. An entity stays, because its version is
# what stops a late event.
_GRANTS = {
    "projection_entity": "SELECT, INSERT, UPDATE (version, tombstoned)",
    "projection_record": "SELECT, INSERT, DELETE",
}
_POLICY = (
    "tenant_id = NULLIF(current_setting('careevidence.tenant_id', true), '')"
    " AND patient_id = NULLIF(current_setting('careevidence.patient_id', true), '')"
)


def upgrade() -> None:
    op.create_table(
        "projection_entity",
        sa.Column("tenant_id", sa.String(64), sa.ForeignKey("tenant.tenant_id"), primary_key=True),
        sa.Column("patient_id", sa.String(64), primary_key=True),
        sa.Column("entity_id", sa.String(128), primary_key=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("tombstoned", sa.Boolean, nullable=False),
    )
    op.create_table(
        "projection_record",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("patient_id", sa.String(64), primary_key=True),
        sa.Column("entity_id", sa.String(128), primary_key=True),
        sa.Column("kind", sa.String(32), primary_key=True),
        sa.Column("record_id", sa.String(160), primary_key=True),
        sa.Column("body", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "patient_id", "entity_id"],
            [
                "projection_entity.tenant_id",
                "projection_entity.patient_id",
                "projection_entity.entity_id",
            ],
            name="fk_projection_record_entity",
        ),
    )
    op.create_table(
        "projection_receipt",
        sa.Column("backend", sa.String(32), primary_key=True),
        sa.Column(
            "event_id", sa.String(64), sa.ForeignKey("outbox_event.event_id"), primary_key=True
        ),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        for table, privileges in _GRANTS.items():
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"CREATE POLICY patient_scope ON {table} FOR ALL"
                f" USING ({_POLICY}) WITH CHECK ({_POLICY})"
            )
            op.execute(f"GRANT {privileges} ON {table} TO careevidence_app")
        # The receipts hold event IDs only. The login that reads the outbox writes them.
        op.execute("GRANT SELECT, INSERT ON projection_receipt TO careevidence_dispatcher")


def downgrade() -> None:
    """Remove the copies. They can be built again from the documents."""
    op.drop_table("projection_receipt")
    op.drop_table("projection_record")
    op.drop_table("projection_entity")
