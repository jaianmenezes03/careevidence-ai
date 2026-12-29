"""Derive the typed edges of one case from its scoped, point-in-time records."""

from __future__ import annotations

from collections.abc import Mapping

from careevidence.agents.graph.model import CaseGraph, Edge, EdgeKind
from careevidence.domain.errors import UpstreamDataError
from careevidence.domain.fhir import (
    FhirReference,
    PatientContext,
    ResourceType,
    ResourceView,
    SourcePointer,
    to_fhir_id,
)

# Change it with any rule below, so edges built by different rules never share an ID.
DERIVATION_VERSION = "h4.1"

_T = ResourceType
_KINDS: Mapping[tuple[ResourceType, ResourceType], EdgeKind] = {
    (_T.CONDITION, _T.PATIENT): EdgeKind.SUBJECT,
    (_T.CONDITION, _T.ENCOUNTER): EdgeKind.ENCOUNTER,
    (_T.COVERAGE, _T.PATIENT): EdgeKind.BENEFICIARY,
    (_T.COVERAGE, _T.ORGANIZATION): EdgeKind.PAYOR,
    (_T.DIAGNOSTIC_REPORT, _T.PATIENT): EdgeKind.SUBJECT,
    (_T.DIAGNOSTIC_REPORT, _T.ENCOUNTER): EdgeKind.ENCOUNTER,
    (_T.DIAGNOSTIC_REPORT, _T.OBSERVATION): EdgeKind.RESULT,
    (_T.DIAGNOSTIC_REPORT, _T.PRACTITIONER): EdgeKind.PERFORMER,
    (_T.DOCUMENT_REFERENCE, _T.PATIENT): EdgeKind.SUBJECT,
    (_T.DOCUMENT_REFERENCE, _T.ENCOUNTER): EdgeKind.ENCOUNTER,
    (_T.DOCUMENT_REFERENCE, _T.SERVICE_REQUEST): EdgeKind.RELATED_REQUEST,
    (_T.DOCUMENT_REFERENCE, _T.DOCUMENT_REFERENCE): EdgeKind.RELATED_DOCUMENT,
    (_T.DOCUMENT_REFERENCE, _T.PRACTITIONER): EdgeKind.DOCUMENT_PRACTITIONER,
    (_T.DOCUMENT_REFERENCE, _T.ORGANIZATION): EdgeKind.CUSTODIAN,
    (_T.ENCOUNTER, _T.PATIENT): EdgeKind.SUBJECT,
    (_T.ENCOUNTER, _T.ORGANIZATION): EdgeKind.SERVICE_PROVIDER,
    (_T.OBSERVATION, _T.PATIENT): EdgeKind.SUBJECT,
    (_T.OBSERVATION, _T.ENCOUNTER): EdgeKind.ENCOUNTER,
    (_T.QUESTIONNAIRE_RESPONSE, _T.PATIENT): EdgeKind.SUBJECT,
    (_T.SERVICE_REQUEST, _T.PATIENT): EdgeKind.SUBJECT,
    (_T.SERVICE_REQUEST, _T.ENCOUNTER): EdgeKind.ENCOUNTER,
    (_T.SERVICE_REQUEST, _T.PRACTITIONER): EdgeKind.REQUESTER,
    (_T.SERVICE_REQUEST, _T.COVERAGE): EdgeKind.INSURANCE,
}


def derive_case_graph(context: PatientContext) -> CaseGraph:
    """Turn every link of the case into one edge, or fail. No link is dropped in silence."""
    views = (context.request, *context.resources, *context.documents)
    known = _index(views)
    patient = FhirReference(ResourceType.PATIENT, to_fhir_id(context.scope.patient_id))
    edges = [
        _edge(context, view.pointer, link, known, patient) for view in views for link in view.links
    ]
    return CaseGraph(
        tenant_id=context.scope.tenant_id,
        patient_id=context.scope.patient_id,
        request=context.request.pointer,
        as_of=context.as_of,
        edges=tuple(sorted(edges, key=lambda e: (str(e.source.reference), e.kind, str(e.target)))),
    )


def _index(views: tuple[ResourceView, ...]) -> dict[FhirReference, SourcePointer]:
    known = {view.pointer.reference.unversioned(): view.pointer for view in views}
    if len(known) != len(views):
        raise UpstreamDataError  # a case holds one version of each record
    return known


def _edge(
    context: PatientContext,
    source: SourcePointer,
    target: FhirReference,
    known: Mapping[FhirReference, SourcePointer],
    patient: FhirReference,
) -> Edge:
    kind = _KINDS.get((source.reference.resource_type, target.resource_type))
    if kind is None:
        raise UpstreamDataError
    if target.resource_type is ResourceType.PATIENT and target.unversioned() != patient:
        raise UpstreamDataError
    found = known.get(target.unversioned())
    if found is not None and target.version not in {None, found.reference.version}:
        found = None  # the source names another version, which this case does not hold
    return Edge(
        tenant_id=context.scope.tenant_id,
        patient_id=context.scope.patient_id,
        kind=kind,
        source=source,
        target=target,
        target_source=found,
        derivation_version=DERIVATION_VERSION,
    )
