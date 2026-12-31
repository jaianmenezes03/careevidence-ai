"""What the MongoDB projection stores and asks for, without the driver.

PostgreSQL row-level security does not reach MongoDB (ADR-021), so every filter is built here
from a scope, and no caller can pass a query.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.projections import ProjectedEntity, ProjectionKind, ProjectionRecord

ENTITIES = "projection_entity"
RECORDS = "projection_record"
# MongoDB refuses 16 MiB. Its format can take several times the size of the JSON, so the limit on
# the JSON is far below that.
MAX_RECORD_BYTES = 1024 * 1024

type Document = dict[str, Any]


def owned_by(scope: FhirScope) -> Document:
    """Match one patient of one tenant. With ``$eq`` a value can never act as an operator."""
    return {"tenant_id": {"$eq": scope.tenant_id}, "patient_id": {"$eq": scope.patient_id}}


def one_entity(scope: FhirScope, entity_id: str) -> Document:
    return owned_by(scope) | {"entity_id": {"$eq": entity_id}}


def one_kind(scope: FhirScope, kind: ProjectionKind) -> Document:
    return owned_by(scope) | {"kind": {"$eq": kind.value}}


def entity_document(scope: FhirScope, entity: ProjectedEntity) -> Document:
    key = _key(scope, entity)
    # The ID holds the whole key, so two writers can never create the same entity twice.
    return {"_id": key, **key, "version": entity.version, "tombstoned": entity.tombstoned}


def record_documents(scope: FhirScope, entity: ProjectedEntity) -> list[Document]:
    """Prepare every record, and refuse all of them when one does not fit."""
    documents = []
    for record in entity.records:
        key = {**_key(scope, entity), "kind": record.kind.value, "record_id": record.record_id}
        documents.append({"_id": key, **key, "body": _checked(record.body)})
    return documents


def entity_from(stored: Mapping[str, Any], records: Iterable[Mapping[str, Any]]) -> ProjectedEntity:
    found = [record_from(record) for record in records]
    found.sort(key=lambda r: (r.kind.value, r.record_id))
    return ProjectedEntity(
        stored["entity_id"], stored["version"], tuple(found), stored["tombstoned"]
    )


def record_from(stored: Mapping[str, Any]) -> ProjectionRecord:
    return ProjectionRecord(ProjectionKind(stored["kind"]), stored["record_id"], stored["body"])


def _key(scope: FhirScope, entity: ProjectedEntity) -> dict[str, str]:
    return {
        "tenant_id": scope.tenant_id,
        "patient_id": scope.patient_id,
        "entity_id": entity.entity_id,
    }


def _checked(body: Mapping[str, Any]) -> Document:
    copy = dict(body)
    try:
        size = len(json.dumps(copy, ensure_ascii=False, allow_nan=False).encode())
    except (TypeError, ValueError, RecursionError):
        raise ValidationError("A projected record is not valid JSON.") from None
    if size > MAX_RECORD_BYTES:
        raise ValidationError("A projected record is too large.")
    # The driver reads some of these names as a reference to another document.
    if _has_operator(copy):
        raise ValidationError("A field name of a projected record starts with '$'.")
    return copy


def _has_operator(value: Any) -> bool:
    if isinstance(value, dict):
        return any(str(key).startswith("$") or _has_operator(item) for key, item in value.items())
    if isinstance(value, list | tuple):
        return any(_has_operator(item) for item in value)
    return False
