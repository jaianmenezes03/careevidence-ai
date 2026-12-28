"""H0 foundation tables (tenant, case, case_run, outbox_event, audit_event).

Revision ID: 0001_h0_foundation
Revises:
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_h0_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenant",
        sa.Column("tenant_id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "case",
        sa.Column("case_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(length=64), sa.ForeignKey("tenant.tenant_id"), nullable=False
        ),
        sa.Column("patient_id", sa.String(length=64), nullable=False),
        sa.Column("service_request_ref", sa.String(length=128), nullable=False),
        sa.Column("policy_family", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_case_tenant_id", "case", ["tenant_id"])
    op.create_index("ix_case_patient_id", "case", ["patient_id"])

    op.create_table(
        "case_run",
        sa.Column("run_id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("case.case_id"), nullable=False),
        sa.Column(
            "tenant_id", sa.String(length=64), sa.ForeignKey("tenant.tenant_id"), nullable=False
        ),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("policy_id", sa.String(length=128), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("configuration_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("draft_revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tenant_id",
            "actor_id",
            "case_id",
            "idempotency_key",
            name="uq_case_run_idempotency",
        ),
    )
    op.create_index("ix_case_run_case_id", "case_run", ["case_id"])
    op.create_index("ix_case_run_tenant_id", "case_run", ["tenant_id"])
    op.create_index("ix_case_run_status", "case_run", ["status"])

    op.create_table(
        "outbox_event",
        sa.Column("event_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(length=64), sa.ForeignKey("tenant.tenant_id"), nullable=False
        ),
        sa.Column("aggregate_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_outbox_event_tenant_id", "outbox_event", ["tenant_id"])
    op.create_index("ix_outbox_event_aggregate_id", "outbox_event", ["aggregate_id"])

    op.create_table(
        "audit_event",
        sa.Column("audit_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(length=64), sa.ForeignKey("tenant.tenant_id"), nullable=False
        ),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource_ref", sa.String(length=128), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_event_tenant_id", "audit_event", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_event_tenant_id", table_name="audit_event")
    op.drop_table("audit_event")

    op.drop_index("ix_outbox_event_aggregate_id", table_name="outbox_event")
    op.drop_index("ix_outbox_event_tenant_id", table_name="outbox_event")
    op.drop_table("outbox_event")

    op.drop_index("ix_case_run_status", table_name="case_run")
    op.drop_index("ix_case_run_tenant_id", table_name="case_run")
    op.drop_index("ix_case_run_case_id", table_name="case_run")
    op.drop_table("case_run")

    op.drop_index("ix_case_patient_id", table_name="case")
    op.drop_index("ix_case_tenant_id", table_name="case")
    op.drop_table("case")

    op.drop_table("tenant")
