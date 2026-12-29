"""Edges are typed, traceable to exact versions, and never dropped or guessed."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.adapters.fhir import build_fixture_reader
from careevidence.agents.graph import derive
from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.model import CaseGraph, Edge, EdgeKind
from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.fhir import (
    FhirReference,
    FhirScope,
    PatientContext,
    ResourceType,
    ResourceView,
    SourcePointer,
)
from careevidence.ingestion.corpus import load_corpus, patient_id_of, request_id_of
from careevidence.ingestion.scenarios import SCENARIOS, tenant_of

FIXTURES = Path(__file__).parents[2] / "data" / "fixtures" / "h1"
SPLITS = json.loads((FIXTURES / "manifests" / "splits.json").read_text(encoding="utf-8"))["splits"]
RECORDED = datetime(2026, 5, 1, tzinfo=UTC)
AS_OF = datetime(2026, 5, 10, tzinfo=UTC)


def view(name: str, *links: str, digest: str = "a", version: str = "1") -> ResourceView:
    reference = FhirReference.parse(f"{name}/_history/{version}")
    return ResourceView(
        pointer=SourcePointer(reference, "test", digest * 64, RECORDED),
        status=None,
        links=tuple(FhirReference.parse(link) for link in links),
    )


REQUEST = view("ServiceRequest/request.1", "Patient/patient.1", "Encounter/visit.1")
VISIT = view("Encounter/visit.1", "Patient/patient.1", "Organization/clinic.1")
REPORT = view("DiagnosticReport/report.1", "Encounter/visit.1", "Observation/value.1")
VALUE = view("Observation/value.1", "Patient/patient.1")
FORM = view("DocumentReference/form.1", "ServiceRequest/request.1", "Practitioner/doctor.1")
PATIENT = view("Patient/patient.1")


def case(
    *resources: ResourceView,
    documents: tuple[ResourceView, ...] = (),
    request: ResourceView = REQUEST,
) -> PatientContext:
    scope = FhirScope("reviewer", "tenant_one", "patient_1")
    return PatientContext(scope, AS_OF, request, resources, documents)


SMALL_CASE = case(PATIENT, VISIT, REPORT, VALUE, documents=(FORM,))


def described(graph: CaseGraph) -> set[tuple[str, str, str, bool]]:
    return {
        (str(e.source.reference.unversioned()), e.kind.value, str(e.target), e.is_resolved)
        for e in graph.edges
    }


def edge_from(graph: CaseGraph, source: str, kind: EdgeKind) -> Edge:
    (found,) = (
        e for e in graph.edges if e.kind is kind and str(e.source.reference.unversioned()) == source
    )
    return found


def test_small_case_gives_exactly_the_expected_edges() -> None:
    assert described(derive_case_graph(SMALL_CASE)) == {
        ("ServiceRequest/request.1", "subject", "Patient/patient.1", True),
        ("ServiceRequest/request.1", "encounter", "Encounter/visit.1", True),
        ("Encounter/visit.1", "subject", "Patient/patient.1", True),
        ("Encounter/visit.1", "service_provider", "Organization/clinic.1", False),
        ("DiagnosticReport/report.1", "encounter", "Encounter/visit.1", True),
        ("DiagnosticReport/report.1", "result", "Observation/value.1", True),
        ("Observation/value.1", "subject", "Patient/patient.1", True),
        ("DocumentReference/form.1", "related_request", "ServiceRequest/request.1", True),
        ("DocumentReference/form.1", "document_practitioner", "Practitioner/doctor.1", False),
    }


@given(st.permutations([PATIENT, VISIT, REPORT, VALUE]), st.booleans())
def test_record_and_link_order_do_not_matter(resources: list[ResourceView], flip: bool) -> None:
    views = [replace(v, links=v.links[::-1]) if flip else v for v in resources]
    assert derive_case_graph(case(*views, documents=(FORM,))) == derive_case_graph(SMALL_CASE)


def test_new_version_of_either_record_changes_only_the_edges_that_touch_it() -> None:
    before = derive_case_graph(SMALL_CASE)
    amended = replace(view("Observation/value.1", version="2", digest="b"), links=VALUE.links)
    after = derive_case_graph(case(PATIENT, VISIT, REPORT, amended, documents=(FORM,)))

    changed = {e.edge_id for e in after.edges} - {e.edge_id for e in before.edges}
    assert changed == {
        edge_from(after, "Observation/value.1", EdgeKind.SUBJECT).edge_id,
        edge_from(after, "DiagnosticReport/report.1", EdgeKind.RESULT).edge_id,
    }


@pytest.mark.parametrize(
    "change",
    [
        {"tenant_id": "tenant_two"},
        {"patient_id": "patient_2"},
        {"kind": EdgeKind.PERFORMER},
        {"target": FhirReference.parse("Organization/clinic.2")},
        {"derivation_version": "other"},
        {"source": replace(VISIT.pointer, content_sha256="c" * 64)},
        {"source": replace(VISIT.pointer, source_system="other")},
        {"source": replace(VISIT.pointer, recorded_at=RECORDED + timedelta(seconds=1))},
        {"source": replace(VISIT.pointer, effective_at=RECORDED)},
    ],
)
def test_every_part_of_an_edge_is_in_its_id(change: dict[str, Any]) -> None:
    edge = edge_from(derive_case_graph(SMALL_CASE), "Encounter/visit.1", EdgeKind.SERVICE_PROVIDER)
    assert replace(edge, **change).edge_id != edge.edge_id


def test_same_instant_in_another_time_zone_keeps_the_id() -> None:
    edge = edge_from(derive_case_graph(SMALL_CASE), "Encounter/visit.1", EdgeKind.SUBJECT)
    local = RECORDED.astimezone(timezone(timedelta(hours=-3)))
    assert replace(edge, source=replace(edge.source, recorded_at=local)).edge_id == edge.edge_id


def test_unknown_relationship_is_an_error() -> None:
    odd = view("Observation/value.1", "Coverage/plan.1")
    with pytest.raises(UpstreamDataError) as caught:
        derive_case_graph(case(odd))
    assert "plan.1" not in str(caught.value)


@pytest.mark.security
def test_link_to_another_patient_is_an_error() -> None:
    with pytest.raises(UpstreamDataError) as caught:
        derive_case_graph(case(view("Observation/value.1", "Patient/patient.2")))
    assert "patient.2" not in str(caught.value)


def test_two_versions_of_one_record_are_an_error() -> None:
    with pytest.raises(UpstreamDataError):
        derive_case_graph(case(VALUE, view("Observation/value.1", version="2")))


@pytest.mark.parametrize(("linked", "resolved"), [("1", True), ("2", False)])
def test_versioned_link_resolves_only_to_that_version(linked: str, resolved: bool) -> None:
    report = view("DiagnosticReport/report.1", f"Observation/value.1/_history/{linked}")
    edge = edge_from(
        derive_case_graph(case(report, VALUE)), "DiagnosticReport/report.1", EdgeKind.RESULT
    )
    assert edge.is_resolved is resolved
    assert edge.target.version == linked


def test_edge_refuses_a_resolved_record_that_is_not_its_target() -> None:
    edge = edge_from(derive_case_graph(SMALL_CASE), "Encounter/visit.1", EdgeKind.SUBJECT)
    with pytest.raises(ValidationError):
        replace(edge, target_source=VALUE.pointer)
    with pytest.raises(ValidationError):
        replace(edge, target=FhirReference.parse("Patient/patient.1/_history/9"))


def test_graph_refuses_foreign_or_repeated_edges() -> None:
    graph = derive_case_graph(SMALL_CASE)
    with pytest.raises(ValidationError):
        replace(graph, tenant_id="tenant_two")
    with pytest.raises(ValidationError):
        replace(graph, patient_id="patient_2")
    with pytest.raises(ValidationError):
        replace(graph, edges=(*graph.edges, graph.edges[0]))


def test_graph_needs_a_time_zone_and_edges_a_derivation_version() -> None:
    graph = derive_case_graph(SMALL_CASE)
    with pytest.raises(ValidationError):
        replace(graph, as_of=AS_OF.replace(tzinfo=None))
    with pytest.raises(ValidationError):
        replace(graph.edges[0], derivation_version="")


def corpus_contexts(split: str) -> Iterator[PatientContext]:
    reader = build_fixture_reader(FIXTURES / "fhir")
    for number, scenario in enumerate(SCENARIOS, start=1):
        patient = patient_id_of(scenario.patient)
        if patient in SPLITS[split]["patients"]:
            actor = ActorContext(
                "reviewer",
                tenant_of(scenario.patient),
                frozenset({Role.REVIEWER}),
                frozenset({patient}),
            )
            scope = FhirScope.for_actor(actor, patient)
            yield reader.get_patient_context(scope, request_id_of(number), scenario.as_of)


@pytest.mark.parametrize(("split", "cases"), [("train", 12), ("selection", 4)])
def test_corpus_edges_point_to_real_versions_and_lose_no_link(split: str, cases: int) -> None:
    contexts = list(corpus_contexts(split))
    assert len(contexts) == cases
    for context in contexts:
        views = (context.request, *context.resources, *context.documents)
        pointers = {v.pointer for v in views}
        graph = derive_case_graph(context)
        assert len(graph.edges) == sum(len(v.links) for v in views) > 0
        for edge in graph.edges:
            assert edge.source in pointers
            assert edge.source.recorded_at <= context.as_of
            in_case = {p for p in pointers if p.reference.unversioned() == edge.target}
            assert in_case == ({edge.target_source} if edge.target_source else set())


def _fields(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        if isinstance(value.get("reference"), str):
            yield path, value["reference"].split("/")[0]
        for key, child in value.items():
            yield from _fields(child, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for child in value:
            yield from _fields(child, path)


def test_type_pair_names_one_field_except_for_document_practitioners() -> None:
    """The reader keeps only the types, so two fields behind one pair would hide a meaning."""
    allowed = {*SPLITS["train"]["patients"], *SPLITS["selection"]["patients"]}
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    for bundle in load_corpus(FIXTURES / "fhir").bundles:
        if bundle.patient_id in allowed:
            for resource in bundle.resources:
                for path, target in _fields(resource):
                    found[resource["resourceType"], target].add(path)

    ambiguous = {pair: paths for pair, paths in found.items() if len(paths) > 1}
    assert ambiguous == {("DocumentReference", "Practitioner"): {"author", "authenticator"}}
    fields = {
        EdgeKind.SERVICE_PROVIDER: "serviceProvider",
        EdgeKind.RELATED_REQUEST: "context.related",
        EdgeKind.RELATED_DOCUMENT: "relatesTo.target",
    }
    for (source, target), paths in found.items():
        if len(paths) == 1:
            kind = derive._KINDS[ResourceType(source), ResourceType(target)]
            (path,) = paths
            assert path.removeprefix("context.") == fields.get(kind, kind.value).removeprefix(
                "context."
            )
