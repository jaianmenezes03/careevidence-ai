"""Case graphs to table rows and back. A row that is not a valid edge is an error."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from careevidence.agents.graph.model import CaseGraph, Edge, EdgeKind
from careevidence.agents.graph.ports import CaseScope
from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.fhir import FhirReference, ResourceType, SourcePointer, to_fhir_id

type Row = dict[str, Any]
type RowView = Mapping[str, Any]


def case_key(graph: CaseGraph) -> Row:
    return {
        "tenant_id": graph.tenant_id,
        "patient_id": graph.patient_id,
        "request_id": graph.request.reference.resource_id,
        "as_of": graph.as_of,
    }


def scope_key(scope: CaseScope) -> Row:
    return {
        "tenant_id": scope.patient.tenant_id,
        "patient_id": scope.patient.patient_id,
        "request_id": to_fhir_id(scope.request_id),
        "as_of": scope.as_of,
    }


def graph_to_row(graph: CaseGraph) -> Row:
    return {**case_key(graph), **_origin_to_row("request", graph.request)}


def edge_to_row(edge: Edge) -> Row:
    return {
        "edge_id": edge.edge_id,
        "kind": edge.kind.value,
        "source_type": edge.source.reference.resource_type.value,
        "source_id": edge.source.reference.resource_id,
        **_origin_to_row("source", edge.source),
        "target_type": edge.target.resource_type.value,
        "target_id": edge.target.resource_id,
        "target_version": edge.target.version,
        **_origin_to_row("held", edge.target_source),
        "derivation_version": edge.derivation_version,
    }


def graph_from_rows(scope: CaseScope, graph: RowView, edges: Iterable[RowView]) -> CaseGraph:
    """Rebuild the edges and compare each ID, which covers every stored field of the edge."""
    try:
        request = FhirReference(
            ResourceType.SERVICE_REQUEST, graph["request_id"], graph["request_version"]
        )
        return CaseGraph(
            tenant_id=scope.patient.tenant_id,
            patient_id=scope.patient.patient_id,
            request=_origin_from_row("request", request, graph),
            as_of=scope.as_of,
            edges=tuple(_edge_from_row(row) for row in edges),
        )
    except (ValidationError, ValueError):
        raise UpstreamDataError from None


def _edge_from_row(row: RowView) -> Edge:
    source = FhirReference(
        ResourceType(row["source_type"]), row["source_id"], row["source_version"]
    )
    target = FhirReference(
        ResourceType(row["target_type"]), row["target_id"], row["target_version"]
    )
    held = None
    if row["held_version"] is not None:
        reference = FhirReference(target.resource_type, target.resource_id, row["held_version"])
        held = _origin_from_row("held", reference, row)
    edge = Edge(
        tenant_id=row["tenant_id"],
        patient_id=row["patient_id"],
        kind=EdgeKind(row["kind"]),
        source=_origin_from_row("source", source, row),
        target=target,
        target_source=held,
        derivation_version=row["derivation_version"],
    )
    if edge.edge_id != row["edge_id"]:
        raise UpstreamDataError
    return edge


def _origin_to_row(prefix: str, origin: SourcePointer | None) -> Row:
    return {
        f"{prefix}_version": None if origin is None else origin.reference.version,
        f"{prefix}_system": None if origin is None else origin.source_system,
        f"{prefix}_sha256": None if origin is None else origin.content_sha256,
        f"{prefix}_recorded_at": None if origin is None else origin.recorded_at,
        f"{prefix}_effective_at": None if origin is None else origin.effective_at,
    }


def _origin_from_row(prefix: str, reference: FhirReference, row: RowView) -> SourcePointer:
    return SourcePointer(
        reference=reference,
        source_system=row[f"{prefix}_system"],
        content_sha256=row[f"{prefix}_sha256"],
        recorded_at=row[f"{prefix}_recorded_at"],
        effective_at=row[f"{prefix}_effective_at"],
    )
