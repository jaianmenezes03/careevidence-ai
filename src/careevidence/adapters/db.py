"""SQLAlchemy 2 foundation metadata and engine factory (Phase H0 schema)."""

from __future__ import annotations

from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
)

metadata = MetaData()

tenant_table = Table(
    "tenant",
    metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("name", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

case_table = Table(
    "case",
    metadata,
    Column("case_id", String(64), primary_key=True),
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), nullable=False, index=True),
    Column("patient_id", String(64), nullable=False, index=True),
    Column("service_request_ref", String(128), nullable=False),
    Column("policy_family", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

case_run_table = Table(
    "case_run",
    metadata,
    Column("run_id", String(64), primary_key=True),
    Column("case_id", String(64), ForeignKey("case.case_id"), nullable=False, index=True),
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), nullable=False, index=True),
    Column("actor_id", String(64), nullable=False),
    Column("policy_id", String(128), nullable=False),
    Column("as_of", DateTime(timezone=True), nullable=False),
    Column("configuration_id", String(128), nullable=False),
    Column("status", String(32), nullable=False, index=True),
    Column("idempotency_key", String(128), nullable=False),
    Column("request_fingerprint", String(64), nullable=False),
    Column("draft_revision", Integer, nullable=False, server_default="0"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "actor_id",
        "case_id",
        "idempotency_key",
        name="uq_case_run_idempotency",
    ),
)

outbox_event_table = Table(
    "outbox_event",
    metadata,
    Column("event_id", String(64), primary_key=True),
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), nullable=False, index=True),
    Column("aggregate_id", String(64), nullable=False, index=True),
    Column("event_type", String(64), nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

audit_event_table = Table(
    "audit_event",
    metadata,
    Column("audit_id", String(64), primary_key=True),
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), nullable=False, index=True),
    Column("actor_id", String(64), nullable=False),
    Column("action", String(64), nullable=False),
    Column("resource_ref", String(128), nullable=False),
    Column("outcome", String(32), nullable=False),
    Column("correlation_id", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def build_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy 2 engine for the configured database URL."""
    return create_engine(database_url, future=True)
