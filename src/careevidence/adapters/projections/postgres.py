"""The baseline projection: JSONB records in PostgreSQL, under row-level security."""

from __future__ import annotations

from sqlalchemy import ColumnElement, Connection, Engine, Table, and_, delete, insert, select
from sqlalchemy.dialects import postgresql, sqlite

from careevidence.adapters.db import (
    projection_entity_table,
    projection_record_table,
    scoped_transaction,
)
from careevidence.adapters.db_errors import database_errors
from careevidence.domain.fhir import FhirScope
from careevidence.domain.projections import ProjectedEntity, ProjectionKind, ProjectionRecord


class SqlProjectionStore:
    """Implements ``ProjectionStore`` with the application login. SQLite is for tests."""

    name = "postgres"

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def apply(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        return self._write(scope, entity, newest_replaced=entity.version - 1)

    def repair(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        return self._write(scope, entity, newest_replaced=entity.version)

    def get(self, scope: FhirScope, entity_id: str) -> ProjectedEntity | None:
        entity, record = projection_entity_table, projection_record_table
        key = ("tenant_id", "patient_id", "entity_id")
        # One statement sees one state, also while another process replaces the entity.
        query = (
            select(
                entity.c.version,
                entity.c.tombstoned,
                record.c.kind,
                record.c.record_id,
                record.c.body,
            )
            .outerjoin(record, and_(*(record.c[name] == entity.c[name] for name in key)))
            .where(_owned(entity, scope), entity.c.entity_id == entity_id)
        )
        with database_errors(), scoped_transaction(self._engine, scope) as connection:
            rows = connection.execute(query).all()
        if not rows:
            return None
        records = [
            ProjectionRecord(ProjectionKind(row.kind), row.record_id, row.body)
            for row in rows
            if row.kind is not None
        ]
        records.sort(key=lambda r: (r.kind.value, r.record_id))
        return ProjectedEntity(entity_id, rows[0].version, tuple(records), rows[0].tombstoned)

    def find(self, scope: FhirScope, kind: ProjectionKind) -> tuple[ProjectionRecord, ...]:
        table = projection_record_table
        query = select(table).where(_owned(table, scope), table.c.kind == kind.value)
        with database_errors(), scoped_transaction(self._engine, scope) as connection:
            rows = connection.execute(query).all()
        # Sorted here, because the order of text depends on the locale of the database.
        rows = sorted(rows, key=lambda row: (row.entity_id, row.record_id))
        return tuple(ProjectionRecord(kind, row.record_id, row.body) for row in rows)

    def _write(self, scope: FhirScope, entity: ProjectedEntity, newest_replaced: int) -> bool:
        table = projection_record_table
        owner = {
            "tenant_id": scope.tenant_id,
            "patient_id": scope.patient_id,
            "entity_id": entity.entity_id,
        }
        with database_errors(), scoped_transaction(self._engine, scope) as connection:
            if not _take(connection, owner, entity, newest_replaced):
                return False
            connection.execute(
                delete(table).where(_owned(table, scope), table.c.entity_id == entity.entity_id)
            )
            rows = [
                {**owner, "kind": r.kind.value, "record_id": r.record_id, "body": dict(r.body)}
                for r in entity.records
            ]
            if rows:
                connection.execute(insert(table), rows)
        return True


def _take(
    connection: Connection, owner: dict[str, str], entity: ProjectedEntity, newest_replaced: int
) -> bool:
    """Write the version and lock the entity, unless the stored version is newer than allowed."""
    table = projection_entity_table
    values = {**owner, "version": entity.version, "tombstoned": entity.tombstoned}
    changes = {"version": entity.version, "tombstoned": entity.tombstoned}
    # The two dialects write the same statement, but SQLAlchemy has one class for each.
    dialect = postgresql if connection.dialect.name == "postgresql" else sqlite
    statement = (
        dialect.insert(table)
        .values(values)
        .on_conflict_do_update(
            index_elements=list(owner),
            set_=changes,
            where=table.c.version <= newest_replaced,
        )
        .returning(table.c.version)
    )
    return connection.execute(statement).scalar_one_or_none() is not None


def _owned(table: Table, scope: FhirScope) -> ColumnElement[bool]:
    """Filter by tenant and patient, also where the database does it again."""
    return and_(table.c.tenant_id == scope.tenant_id, table.c.patient_id == scope.patient_id)
