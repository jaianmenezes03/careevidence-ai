"""Scope, version and point-in-time rules shared by every FHIR source."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Protocol

from careevidence.adapters.fhir.projection import Resource, owner_of, project, quoted_value
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.evidence import CitedSource, FhirLocator
from careevidence.domain.fhir import (
    DocumentFilters,
    FhirReference,
    FhirScope,
    PatientContext,
    ResourceType,
    ResourceView,
    to_fhir_id,
)
from careevidence.domain.validation import require_aware

_CONTEXT_TYPES = (
    ResourceType.PATIENT,
    ResourceType.COVERAGE,
    ResourceType.ENCOUNTER,
    ResourceType.CONDITION,
    ResourceType.OBSERVATION,
    ResourceType.DIAGNOSTIC_REPORT,
    ResourceType.QUESTIONNAIRE_RESPONSE,
)


def _recency(view: ResourceView) -> tuple[datetime, int, str]:
    """Order versions by recorded time, then by version, whatever order the source used."""
    version = view.pointer.reference.version or ""
    return view.pointer.recorded_at, int(version) if version.isdecimal() else -1, version


class FhirSource(Protocol):
    """Raw access to FHIR records. Results are untrusted until the reader checks them."""

    def read(self, reference: FhirReference) -> Resource | None:
        """Return the referenced version, or the current one when no version is given."""
        ...

    def patient_versions(
        self, patient_id: str, types: Iterable[ResourceType]
    ) -> Iterable[Resource]:
        """Return every version of the given types that belongs to a FHIR patient ID."""
        ...


class ScopedFhirReader:
    """``FhirReadPort`` implementation that re-checks ownership on every record."""

    def __init__(self, source: FhirSource) -> None:
        self._source = source

    def get_patient_context(
        self, scope: FhirScope, request_id: str, as_of: datetime
    ) -> PatientContext:
        require_aware(as_of, "as_of")
        request_fhir_id = to_fhir_id(request_id)
        views = self._visible_at(
            scope,
            (ResourceType.SERVICE_REQUEST, ResourceType.DOCUMENT_REFERENCE, *_CONTEXT_TYPES),
            as_of,
        )
        by_type: dict[ResourceType, list[ResourceView]] = {}
        for view in views:
            by_type.setdefault(view.pointer.reference.resource_type, []).append(view)
        for request in by_type.get(ResourceType.SERVICE_REQUEST, []):
            if request.pointer.reference.resource_id == request_fhir_id:
                return PatientContext(
                    scope=scope,
                    as_of=as_of,
                    request=request,
                    resources=tuple(v for t in _CONTEXT_TYPES for v in by_type.get(t, [])),
                    documents=tuple(by_type.get(ResourceType.DOCUMENT_REFERENCE, [])),
                )
        raise NotFoundError

    def read_resource(
        self, scope: FhirScope, reference: FhirReference, version: str | None = None
    ) -> ResourceView:
        if version is not None:
            if reference.version not in {None, version}:
                raise ValidationError("Conflicting FHIR versions requested.")
            reference = FhirReference(reference.resource_type, reference.resource_id, version)
        return self._read(scope, reference)[1]

    def read_cited(self, scope: FhirScope, locator: FhirLocator) -> CitedSource:
        """Implement ``RecordCitationPort``: the value inside one exact version."""
        resource, view = self._read(scope, locator.reference)
        try:
            return CitedSource(
                sha256=view.pointer.content_sha256,
                quote=quoted_value(resource, locator.json_pointer),
                title=dict(view.attributes).get("name"),
                recorded_at=view.pointer.recorded_at,
                effective_at=view.pointer.effective_at,
            )
        except ValidationError as exc:
            raise UpstreamDataError from exc

    def _read(self, scope: FhirScope, reference: FhirReference) -> tuple[Resource, ResourceView]:
        resource = self._source.read(reference)
        if resource is None or not self._is_readable(scope, resource):
            raise NotFoundError
        view = project(resource)
        found = view.pointer.reference
        if found.unversioned() != reference.unversioned() or (
            reference.version not in {None, found.version}
        ):
            raise UpstreamDataError
        return resource, view

    def list_documents(
        self, scope: FhirScope, patient_id: str, filters: DocumentFilters
    ) -> tuple[ResourceView, ...]:
        if patient_id != scope.patient_id:
            raise NotFoundError
        documents = self._visible_at(scope, (ResourceType.DOCUMENT_REFERENCE,), filters.as_of)
        return tuple(
            d
            for d in documents
            if filters.document_type in {None, dict(d.attributes)["code"]}
            and (filters.encounter is None or filters.encounter in d.links)
        )

    @staticmethod
    def _is_readable(scope: FhirScope, resource: Resource) -> bool:
        """Allow the scoped patient's records and records shared by the same tenant."""
        owner = owner_of(resource)
        if owner is None:
            return False
        tenant_id, patient_id = owner
        return tenant_id == scope.tenant_id and patient_id in {None, scope.patient_id}

    def _visible_at(
        self, scope: FhirScope, types: tuple[ResourceType, ...], as_of: datetime
    ) -> list[ResourceView]:
        """Return the latest version of each record known and effective at ``as_of``."""
        latest: dict[FhirReference, ResourceView] = {}
        for resource in self._source.patient_versions(to_fhir_id(scope.patient_id), types):
            if owner_of(resource) != (scope.tenant_id, scope.patient_id):
                raise UpstreamDataError  # a scoped query must never return someone else's record
            view = project(resource)
            key = view.pointer.reference.unversioned()
            if key.resource_type not in types:
                raise UpstreamDataError
            if view.pointer.recorded_at <= as_of and (
                key not in latest or _recency(latest[key]) < _recency(view)
            ):
                latest[key] = view
        visible = [
            v
            for v in latest.values()
            if v.pointer.effective_at is None or v.pointer.effective_at <= as_of
        ]
        return sorted(visible, key=lambda v: (v.pointer.recorded_at, str(v.pointer.reference)))
