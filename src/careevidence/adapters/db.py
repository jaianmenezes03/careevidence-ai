"""SQLAlchemy 2 metadata, engine factory and scoped transactions."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Connection,
    DateTime,
    Dialect,
    Double,
    Engine,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    TypeDecorator,
    UniqueConstraint,
    create_engine,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql.base import ischema_names
from sqlalchemy.types import UserDefinedType

from careevidence.domain.fhir import FhirScope
from careevidence.domain.validation import require_domain_id

metadata = MetaData()


class UtcDateTime(TypeDecorator[datetime]):
    """Aware datetimes in UTC. SQLite drops the offset, so it is restored on read."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Vector(UserDefinedType[Sequence[float]]):
    """The ``vector`` type of pgvector, without a fixed length: each index states its own.

    The numbers are single precision, so a value can lose digits. Read as a tuple.
    """

    cache_ok = True
    render_bind_cast = True

    def get_col_spec(self, **_: Any) -> str:
        return "vector"

    def bind_processor(self, dialect: Dialect) -> Callable[[Sequence[float] | None], str | None]:
        return lambda value: (
            None if value is None else f"[{','.join(map(repr, map(float, value)))}]"
        )

    def result_processor(
        self, dialect: Dialect, coltype: object
    ) -> Callable[[str | None], tuple[float, ...] | None]:
        return lambda value: (
            None if value is None else tuple(map(float, value.strip("[]").split(",")))
        )


ischema_names["vector"] = Vector  # so a comparison with the database knows the type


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
    Column("schema_version", Integer, nullable=False, server_default="1"),
    # Empty only for events that no projection has to order.
    Column("projection_version", Integer, nullable=True),
    # Set only when Temporal has accepted the workflow of the event (ADR-027).
    Column("published_at", UtcDateTime, nullable=True),
    Column("created_at", UtcDateTime, nullable=False),
    Index(
        "ix_outbox_event_pending",
        "event_type",
        "created_at",
        "event_id",
        postgresql_where=text("published_at IS NULL"),
        sqlite_where=text("published_at IS NULL"),
    ),
    Index(
        "uq_outbox_event_projection_version",
        "tenant_id",
        "aggregate_id",
        "projection_version",
        unique=True,
    ),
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
    Column("created_at", UtcDateTime, nullable=False),
    # Empty for a read outside a run. The application can only read the events of one run.
    Column("run_id", String(64), nullable=True),
    Index("ix_audit_event_run", "tenant_id", "run_id", "created_at", "audit_id"),
)


# The tables in PATIENT_TABLES hold patient data: tenant_id and patient_id are in each row and in
# each foreign key between them, and their migrations add row-level security (ADR-010).

document_table = Table(
    "document",
    metadata,
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), primary_key=True),
    Column("document_id", String(64), primary_key=True),
    Column("patient_id", String(64), nullable=False),
    Column("projection_version", Integer, nullable=False),
    Column("created_at", UtcDateTime, nullable=False),
    Column("tombstoned_at", UtcDateTime, nullable=True),
    UniqueConstraint("tenant_id", "patient_id", "document_id", name="uq_document_patient"),
)

document_version_table = Table(
    "document_version",
    metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("document_id", String(64), primary_key=True),
    Column("version_id", String(64), primary_key=True),
    Column("patient_id", String(64), nullable=False),
    Column("content_sha256", String(64), nullable=False),
    Column("media_type", Text, nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("recorded_at", UtcDateTime, nullable=False),
    Column("effective_at", UtcDateTime, nullable=True),
    Column("supersedes", String(64), nullable=True),
    Column("state", String(32), nullable=False),
    Column("parser_version", Text, nullable=True),
    Column("pages_json", Text, nullable=True),
    Column("created_at", UtcDateTime, nullable=False),
    Column("failure_reason", String(32), nullable=True),
    ForeignKeyConstraint(
        ["tenant_id", "patient_id", "document_id"],
        ["document.tenant_id", "document.patient_id", "document.document_id"],
        name="fk_document_version_document",
    ),
    ForeignKeyConstraint(
        ["tenant_id", "patient_id", "document_id", "supersedes"],
        [
            "document_version.tenant_id",
            "document_version.patient_id",
            "document_version.document_id",
            "document_version.version_id",
        ],
        name="fk_document_version_supersedes",
    ),
    UniqueConstraint(
        "tenant_id", "patient_id", "document_id", "version_id", name="uq_document_version_patient"
    ),
    # Only inside one document. A wider constraint would tell a caller that another patient
    # has the same file, because unique checks ignore row-level security.
    UniqueConstraint(
        "tenant_id",
        "patient_id",
        "document_id",
        "content_sha256",
        name="uq_document_version_content",
    ),
    UniqueConstraint(
        "tenant_id",
        "patient_id",
        "document_id",
        "version_id",
        "content_sha256",
        name="uq_document_version_source",
    ),
    CheckConstraint(
        "state IN ('INCOMPLETE', 'UNEMBEDDED', 'FAILED', 'READY')", name="ck_document_version_state"
    ),
    CheckConstraint(
        "(parser_version IS NULL) = (pages_json IS NULL)", name="ck_document_version_parsed"
    ),
    CheckConstraint(
        "failure_reason IS NULL OR state = 'FAILED'", name="ck_document_version_failure"
    ),
    Index("ix_document_version_content", "tenant_id", "patient_id", "content_sha256"),
)

_VERSION_KEY = ["tenant_id", "patient_id", "document_id", "version_id"]
_VERSION_TARGET = [f"document_version.{column}" for column in _VERSION_KEY]

document_block_table = Table(
    "document_block",
    metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("document_id", String(64), primary_key=True),
    Column("version_id", String(64), primary_key=True),
    Column("block_id", String(64), primary_key=True),
    Column("patient_id", String(64), nullable=False),
    Column("position", Integer, nullable=False),
    Column("kind", String(32), nullable=False),
    Column("page", Integer, nullable=False),
    Column("x0", Double, nullable=False),
    Column("y0", Double, nullable=False),
    Column("x1", Double, nullable=False),
    Column("y1", Double, nullable=False),
    Column("text", Text, nullable=False),
    Column("cells_json", Text, nullable=False),
    Column("confidence", Double, nullable=True),
    ForeignKeyConstraint(_VERSION_KEY, _VERSION_TARGET, name="fk_document_block_version"),
    UniqueConstraint(
        "tenant_id", "document_id", "version_id", "position", name="uq_document_block_position"
    ),
)

# Parents and children share the table. A parent has a title and no parent_id; a child is the
# opposite and carries its sources and hash.
document_chunk_table = Table(
    "document_chunk",
    metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("document_id", String(64), primary_key=True),
    Column("version_id", String(64), primary_key=True),
    Column("chunk_id", String(64), primary_key=True),
    Column("patient_id", String(64), nullable=False),
    Column("parent_id", String(64), nullable=True),
    Column("position", Integer, nullable=False),
    Column("title", Text, nullable=True),
    Column("text", Text, nullable=False),
    Column("sources_json", Text, nullable=True),
    Column("chunk_hash", String(64), nullable=True),
    Column("splitter_version", Text, nullable=True),
    Column("token_count", Integer, nullable=True),
    ForeignKeyConstraint(_VERSION_KEY, _VERSION_TARGET, name="fk_document_chunk_version"),
    ForeignKeyConstraint(
        ["tenant_id", "document_id", "version_id", "parent_id"],
        [
            "document_chunk.tenant_id",
            "document_chunk.document_id",
            "document_chunk.version_id",
            "document_chunk.chunk_id",
        ],
        name="fk_document_chunk_parent",
    ),
    UniqueConstraint(
        "tenant_id",
        "document_id",
        "version_id",
        "parent_id",
        "position",
        name="uq_document_chunk_position",
    ),
    CheckConstraint(
        "(parent_id IS NULL) = (title IS NOT NULL)"
        " AND (parent_id IS NULL) = (sources_json IS NULL)"
        " AND (parent_id IS NULL) = (chunk_hash IS NULL)"
        " AND (parent_id IS NULL) = (splitter_version IS NULL)"
        " AND (parent_id IS NULL) = (token_count IS NULL)",
        name="ck_document_chunk_shape",
    ),
)

# document_id and version_id are filled only for page evidence. Their foreign key includes the
# hash, so the database refuses a citation of bytes that the version does not have.
evidence_reference_table = Table(
    "evidence_reference",
    metadata,
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), primary_key=True),
    Column("evidence_id", String(64), primary_key=True),
    Column("patient_id", String(64), nullable=False),
    Column("source_id", String(64), nullable=False),
    Column("source_version", Text, nullable=False),
    Column("source_sha256", String(64), nullable=False),
    Column("locator_kind", String(16), nullable=False),
    Column("locator_json", Text, nullable=False),
    Column("document_id", String(64), nullable=True),
    Column("version_id", String(64), nullable=True),
    Column("created_at", UtcDateTime, nullable=False),
    ForeignKeyConstraint(
        [*_VERSION_KEY, "source_sha256"],
        [*_VERSION_TARGET, "document_version.content_sha256"],
        name="fk_evidence_reference_version",
    ),
    CheckConstraint(
        "(locator_kind = 'page' AND document_id IS NOT NULL AND version_id IS NOT NULL"
        " AND document_id = source_id AND version_id = source_version)"
        " OR (locator_kind IN ('fhir', 'policy') AND document_id IS NULL AND version_id IS NULL)",
        name="ck_evidence_reference_source",
    ),
    Index("ix_evidence_reference_version", *_VERSION_KEY),
)

_ACTIVE_RUN = "status IN ('REQUESTED', 'RUNNING')"

# Like the outbox, it has no patient column and no row-level security: the dispatcher works for
# every patient. It holds opaque IDs only, and only the dispatcher role can read it.
ingestion_run_table = Table(
    "ingestion_run",
    metadata,
    Column("run_id", String(64), primary_key=True),
    Column("event_id", String(64), ForeignKey("outbox_event.event_id"), nullable=False),
    Column("tenant_id", String(64), nullable=False),
    Column("document_id", String(64), nullable=False),
    Column("version_id", String(64), nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_at", UtcDateTime, nullable=False),
    Column("finished_at", UtcDateTime, nullable=True),
    ForeignKeyConstraint(
        ["tenant_id", "document_id", "version_id"],
        [
            "document_version.tenant_id",
            "document_version.document_id",
            "document_version.version_id",
        ],
        name="fk_ingestion_run_version",
    ),
    UniqueConstraint("event_id", name="uq_ingestion_run_event"),
    CheckConstraint(
        "status IN ('REQUESTED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELED')",
        name="ck_ingestion_run_status",
    ),
    CheckConstraint(f"(finished_at IS NULL) = ({_ACTIVE_RUN})", name="ck_ingestion_run_finished"),
    # One active ingestion per document version, whatever Temporal still remembers.
    Index(
        "uq_ingestion_run_active",
        "tenant_id",
        "document_id",
        "version_id",
        unique=True,
        postgresql_where=text(_ACTIVE_RUN),
        sqlite_where=text(_ACTIVE_RUN),
    ),
)

_CASE_KEY = ("tenant_id", "patient_id", "request_id", "as_of")

# One row for each graph. It keeps the request, which has no edge when it links to nothing.
case_graph_table = Table(
    "case_graph",
    metadata,
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), primary_key=True),
    Column("patient_id", String(64), primary_key=True),
    Column("request_id", String(64), primary_key=True),
    Column("as_of", UtcDateTime, primary_key=True),
    Column("request_version", String(64), nullable=False),
    Column("request_system", Text, nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("request_recorded_at", UtcDateTime, nullable=False),
    Column("request_effective_at", UtcDateTime, nullable=True),
)

# target_version is the version written in the source. The held_* columns describe the target
# record of the same case, and are empty when the case does not hold it.
graph_edge_table = Table(
    "graph_edge",
    metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("patient_id", String(64), primary_key=True),
    Column("request_id", String(64), primary_key=True),
    Column("as_of", UtcDateTime, primary_key=True),
    Column("edge_id", String(64), primary_key=True),
    Column("kind", String(32), nullable=False),
    Column("source_type", String(32), nullable=False),
    Column("source_id", String(64), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("source_system", Text, nullable=False),
    Column("source_sha256", String(64), nullable=False),
    Column("source_recorded_at", UtcDateTime, nullable=False),
    Column("source_effective_at", UtcDateTime, nullable=True),
    Column("target_type", String(32), nullable=False),
    Column("target_id", String(64), nullable=False),
    Column("target_version", String(64), nullable=True),
    Column("held_version", String(64), nullable=True),
    Column("held_system", Text, nullable=True),
    Column("held_sha256", String(64), nullable=True),
    Column("held_recorded_at", UtcDateTime, nullable=True),
    Column("held_effective_at", UtcDateTime, nullable=True),
    Column("derivation_version", Text, nullable=False),
    ForeignKeyConstraint(
        _CASE_KEY, [f"case_graph.{name}" for name in _CASE_KEY], name="fk_graph_edge_case_graph"
    ),
    CheckConstraint(
        "(held_version IS NULL) = (held_system IS NULL)"
        " AND (held_version IS NULL) = (held_sha256 IS NULL)"
        " AND (held_version IS NULL) = (held_recorded_at IS NULL)"
        " AND (held_version IS NOT NULL OR held_effective_at IS NULL)",
        name="ck_graph_edge_held",
    ),
)

# Copies of patient data that can be built again (ADR-021).
projection_entity_table = Table(
    "projection_entity",
    metadata,
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), primary_key=True),
    Column("patient_id", String(64), primary_key=True),
    Column("entity_id", String(128), primary_key=True),
    Column("version", Integer, nullable=False),
    Column("tombstoned", Boolean, nullable=False),
)

projection_record_table = Table(
    "projection_record",
    metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("patient_id", String(64), primary_key=True),
    Column("entity_id", String(128), primary_key=True),
    Column("kind", String(32), primary_key=True),
    Column("record_id", String(160), primary_key=True),
    Column("body", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    ForeignKeyConstraint(
        ["tenant_id", "patient_id", "entity_id"],
        [
            "projection_entity.tenant_id",
            "projection_entity.patient_id",
            "projection_entity.entity_id",
        ],
        name="fk_projection_record_entity",
    ),
)

# Which events each backend applied. It has IDs only, so it is not a patient table.
projection_receipt_table = Table(
    "projection_receipt",
    metadata,
    Column("backend", String(32), primary_key=True),
    Column("event_id", String(64), ForeignKey("outbox_event.event_id"), primary_key=True),
    Column("applied_at", UtcDateTime, nullable=False),
)

# The searches of a PostgreSQL retriever (ADR-021). Everything here is a copy.
search_index_table = Table(
    "search_index",
    metadata,
    Column("index_name", String(100), primary_key=True),
    Column("alias", String(40), nullable=False),
    Column("kind", String(16), nullable=False),
    # What a reader checks before it trusts the index.
    Column("schema_version", Integer, nullable=False),
    Column("model_id", Text, nullable=False),
    Column("dimension", Integer, nullable=False),
    Column("manifest_json", Text, nullable=False),
    # Empty for an index that is not published.
    Column("mark", String(16), nullable=True),
    Column("created_at", UtcDateTime, nullable=False),
    CheckConstraint("kind IN ('patient', 'policy')", name="ck_search_index_kind"),
    CheckConstraint("mark IN ('live', 'previous')", name="ck_search_index_mark"),
    UniqueConstraint("alias", "mark", name="uq_search_index_mark"),
)


def _search_chunk_columns() -> tuple[Column[Any], ...]:
    return (
        Column("parent_id", String(64), nullable=False),
        Column("sibling_order", Integer, nullable=False),
        Column("text", Text, nullable=False),
        Column("sources_json", Text, nullable=False),
        Column("chunk_hash", String(64), nullable=False),
        Column("splitter_version", Text, nullable=False),
        Column("token_count", Integer, nullable=False),
        Column("content_sha256", String(64), nullable=False),
        Column("embedding", Vector().with_variant(Text(), "sqlite"), nullable=False),
    )


# The key starts with the scope of a search, so a search reads only the chunks of one patient.
search_patient_chunk_table = Table(
    "search_patient_chunk",
    metadata,
    Column("index_name", String(100), ForeignKey("search_index.index_name"), primary_key=True),
    Column("tenant_id", String(64), ForeignKey("tenant.tenant_id"), primary_key=True),
    Column("patient_id", String(64), primary_key=True),
    Column("chunk_id", String(64), primary_key=True),
    *_search_chunk_columns(),
    Column("reference", Text, nullable=False),
    Column("source_system", Text, nullable=False),
    Column("document_type", Text, nullable=False),
    Column("encounters", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("recorded_at", UtcDateTime, nullable=False),
    Column("effective_at", UtcDateTime, nullable=True),
    Column("superseded_at", UtcDateTime, nullable=True),
)

# Policies are public and fictional, so this is not a patient table.
search_policy_chunk_table = Table(
    "search_policy_chunk",
    metadata,
    Column("index_name", String(100), ForeignKey("search_index.index_name"), primary_key=True),
    Column("chunk_id", String(64), primary_key=True),
    *_search_chunk_columns(),
    Column("policy_id", String(128), nullable=False),
    Column("revision", Text, nullable=False),
    Column("section", Text, nullable=False),
    Column("effective_from", UtcDateTime, nullable=True),
    Column("effective_to", UtcDateTime, nullable=True),
)

# The Cost Ledger (ADR-011). A budget is shared by every tenant, and no row has patient data.
cost_budget_table = Table(
    "cost_budget",
    metadata,
    Column("budget_id", String(64), primary_key=True),
    Column("limit_nano", BigInteger, nullable=False),
    Column("last_reserved_at", UtcDateTime, nullable=True),
    CheckConstraint("limit_nano >= 0", name="ck_cost_budget_limit"),
)

# One row for each attempt. Without ``cost_nano`` it is open, and its reservation counts.
cost_entry_table = Table(
    "cost_entry",
    metadata,
    Column("call_id", String(64), primary_key=True),
    Column("attempt", Integer, primary_key=True),
    Column("budget_id", String(64), ForeignKey("cost_budget.budget_id"), nullable=False),
    Column("tenant_id", String(64), nullable=False),
    Column("run_id", String(64), nullable=False),
    Column("component", String(16), nullable=False),
    Column("route", String(64), nullable=False),
    Column("reserved_nano", BigInteger, nullable=False),
    Column("created_at", UtcDateTime, nullable=False),
    Column("cost_nano", BigInteger, nullable=True),
    Column("input_tokens", BigInteger, nullable=True),
    Column("output_tokens", BigInteger, nullable=True),
    Column("latency_ms", BigInteger, nullable=True),
    Column("model", Text, nullable=True),
    Column("provider", Text, nullable=True),
    Column("failure", String(64), nullable=True),
    Column("closed_at", UtcDateTime, nullable=True),
    CheckConstraint("attempt >= 1", name="ck_cost_entry_attempt"),
    CheckConstraint("reserved_nano >= 0 AND cost_nano >= 0", name="ck_cost_entry_amounts"),
    Index("ix_cost_entry_budget", "budget_id"),
    Index("ix_cost_entry_run", "tenant_id", "run_id"),
)

PATIENT_TABLES = (
    document_table,
    document_version_table,
    document_block_table,
    document_chunk_table,
    evidence_reference_table,
    case_graph_table,
    graph_edge_table,
    projection_entity_table,
    projection_record_table,
    search_patient_chunk_table,
)

_SET_SCOPE = text(
    "SELECT set_config('careevidence.tenant_id', :tenant_id, true),"
    " set_config('careevidence.patient_id', :patient_id, true)"
)
# Counts every role the login can act as, because a member can switch to it with SET ROLE.
_UNSAFE_ROLE = text(
    "SELECT EXISTS (SELECT 1 FROM pg_roles r WHERE (r.rolsuper OR r.rolbypassrls)"
    " AND pg_has_role(session_user, r.oid, 'MEMBER'))"
    " OR EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
    " WHERE n.nspname = current_schema() AND c.relname = ANY(:tables)"
    " AND pg_has_role(session_user, c.relowner, 'MEMBER'))"
)


class UnsafeDatabaseRoleError(RuntimeError):
    """The application login could ignore or remove row-level security."""


def build_engine(database_url: str) -> Engine:
    """Create an engine whose errors never print bound values, which may be document text."""
    engine = create_engine(database_url, hide_parameters=True)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


def _enable_sqlite_foreign_keys(connection: Any, _record: object) -> None:
    connection.execute("PRAGMA foreign_keys=ON")


def require_restricted_role(engine: Engine) -> None:
    """Refuse a login that is a superuser, has BYPASSRLS or owns a patient table."""
    if engine.dialect.name != "postgresql":
        return
    with engine.connect() as connection:
        names = [table.name for table in PATIENT_TABLES]
        if connection.execute(_UNSAFE_ROLE, {"tables": names}).scalar_one():
            raise UnsafeDatabaseRoleError(
                "The application database role can bypass row-level security."
            )


@contextmanager
def scoped_transaction(engine: Engine, scope: FhirScope) -> Iterator[Connection]:
    """Open one transaction limited to one patient. The scope ends with the transaction."""
    require_domain_id(scope.tenant_id)
    require_domain_id(scope.patient_id)
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(
                _SET_SCOPE, {"tenant_id": scope.tenant_id, "patient_id": scope.patient_id}
            )
        yield connection
