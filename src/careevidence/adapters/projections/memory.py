"""In-memory projection, the reference for the contract of the other backends."""

from __future__ import annotations

from careevidence.domain.fhir import FhirScope
from careevidence.domain.projections import ProjectedEntity, ProjectionKind, ProjectionRecord

type _Owner = tuple[str, str]


class InMemoryProjectionStore:
    """Implements ``ProjectionStore``."""

    name = "memory"

    def __init__(self) -> None:
        self._entities: dict[_Owner, dict[str, ProjectedEntity]] = {}

    def apply(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        return self._write(scope, entity, oldest=entity.version - 1)

    def repair(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        return self._write(scope, entity, oldest=entity.version)

    def get(self, scope: FhirScope, entity_id: str) -> ProjectedEntity | None:
        return self._owned(scope).get(entity_id)

    def find(self, scope: FhirScope, kind: ProjectionKind) -> tuple[ProjectionRecord, ...]:
        return tuple(
            record
            for _, entity in sorted(self._owned(scope).items())
            for record in sorted(entity.records, key=lambda r: r.record_id)
            if record.kind is kind
        )

    def _write(self, scope: FhirScope, entity: ProjectedEntity, oldest: int) -> bool:
        owned = self._owned(scope)
        stored = owned.get(entity.entity_id)
        if stored is not None and stored.version > oldest:
            return False
        records = sorted(entity.records, key=lambda r: (r.kind.value, r.record_id))
        owned[entity.entity_id] = ProjectedEntity(
            entity.entity_id, entity.version, tuple(records), entity.tombstoned
        )
        return True

    def _owned(self, scope: FhirScope) -> dict[str, ProjectedEntity]:
        return self._entities.setdefault((scope.tenant_id, scope.patient_id), {})
