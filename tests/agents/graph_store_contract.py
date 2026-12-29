"""Behavior every case graph store must have, whatever holds the edges.

Subclass ``GraphStoreContract`` and implement ``build``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from careevidence.adapters.fhir import build_fixture_reader
from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.model import CaseGraph, EdgeKind
from careevidence.agents.graph.ports import (
    CaseGraphStore,
    CaseScope,
    Direction,
    Hop,
    Traversal,
    TraversalLimitError,
    TraversalQuery,
)
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import FhirReference, FhirScope, PatientContext, ResourceView
from tests.agents.test_graph_derivation import (
    AS_OF,
    FIXTURES,
    FORM,
    PATIENT,
    REPORT,
    REQUEST,
    VALUE,
    VISIT,
    corpus_contexts,
    view,
)

GOLD = json.loads((Path(__file__).parent / "fixtures" / "multi_hop.json").read_text("utf-8"))
QUESTIONS = GOLD["questions"]
ALL_KINDS = frozenset(EdgeKind)
LATER = AS_OF + timedelta(days=1)
SCOPE = CaseScope(FhirScope("reviewer", "tenant_one", "patient_1"), "request_1", AS_OF)


def graph_of(
    *resources: ResourceView,
    documents: tuple[ResourceView, ...] = (),
    request: ResourceView = REQUEST,
    scope: CaseScope = SCOPE,
) -> CaseGraph:
    return derive_case_graph(
        PatientContext(scope.patient, scope.as_of, request, resources, documents)
    )


SMALL_GRAPH = graph_of(PATIENT, VISIT, REPORT, VALUE, documents=(FORM,))


def ask(
    root: str = "ServiceRequest/request.1",
    *kinds: EdgeKind,
    direction: Direction = Direction.BOTH,
    depth: int = 6,
    nodes: int = 200,
) -> TraversalQuery:
    return TraversalQuery(
        FhirReference.parse(root), frozenset(kinds) or ALL_KINDS, direction, depth, nodes
    )


def reached(answer: Traversal) -> set[str]:
    return {str(path.end.unversioned()) for path in answer.paths}


def described(hop: Hop) -> str:
    start, end = (str(r).replace("/_history/", "@") for r in (hop.start, hop.end))
    kind = hop.edge.kind.value
    return f"{start} <-{kind}- {end}" if hop.backward else f"{start} -{kind}-> {end}"


class GraphStoreContract:
    """Shared contract suite. Not collected on its own."""

    def build(self, graphs: Sequence[CaseGraph]) -> CaseGraphStore:
        raise NotImplementedError

    @pytest.fixture
    def small(self) -> CaseGraphStore:
        return self.build([SMALL_GRAPH])

    @pytest.mark.parametrize("gold", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
    def test_gold_paths_with_the_origin_of_each_hop(self, gold: dict[str, Any]) -> None:
        store = self.build([derive_case_graph(c) for c in corpus_contexts("train")])
        patient = FhirScope("reviewer", gold["tenant"], gold["patient"])
        scope = CaseScope(patient, gold["request"], datetime.fromisoformat(gold["as_of"]))
        kinds = [EdgeKind(kind) for kind in gold["kinds"]]
        direction, depth = Direction(gold["direction"]), gold["max_depth"]
        answer = store.traverse(scope, ask(gold["root"], *kinds, direction=direction, depth=depth))

        found = [[described(hop) for hop in path.hops] for path in answer.paths]
        assert sorted(found) == sorted(gold["paths"])
        reader = build_fixture_reader(FIXTURES / "fhir")
        for path in answer.paths:
            for hop in path.hops:
                origin = hop.edge.source
                assert reader.read_resource(patient, origin.reference).pointer == origin

    def test_direction_is_respected(self, small: CaseGraphStore) -> None:
        def follow(root: str, direction: Direction) -> set[str]:
            query = ask(root, EdgeKind.ENCOUNTER, direction=direction)
            return reached(small.traverse(SCOPE, query))

        visit, report = "Encounter/visit.1", "DiagnosticReport/report.1"
        request = "ServiceRequest/request.1"
        assert follow(visit, Direction.OUTGOING) == set()
        assert follow(visit, Direction.INCOMING) == {request, report}
        assert follow(visit, Direction.BOTH) == {request, report}
        assert follow(report, Direction.OUTGOING) == {visit}
        assert follow(report, Direction.INCOMING) == set()
        assert follow(report, Direction.BOTH) == {visit, request}

    def test_only_allowed_kinds_are_followed(self, small: CaseGraphStore) -> None:
        answer = small.traverse(SCOPE, ask("ServiceRequest/request.1", EdgeKind.ENCOUNTER))
        assert reached(answer) == {"Encounter/visit.1", "DiagnosticReport/report.1"}

    def test_cycle_ends_and_never_returns_to_the_root(self) -> None:
        first = view("DocumentReference/a.1", "DocumentReference/b.1")
        second = view("DocumentReference/b.1", "DocumentReference/c.1")
        third = view("DocumentReference/c.1", "DocumentReference/a.1", "DocumentReference/c.1")
        store = self.build([graph_of(documents=(first, second, third))])
        answer = store.traverse(
            SCOPE, ask("DocumentReference/a.1", direction=Direction.OUTGOING, depth=2)
        )
        assert [str(p.end.unversioned()) for p in answer.paths] == [
            "DocumentReference/b.1",
            "DocumentReference/c.1",
        ]

    def test_equal_paths_give_one_answer_chosen_by_edge_id(self) -> None:
        middles = [
            view(f"DocumentReference/m.{n}", "DocumentReference/end.1", digest=f"{n}")
            for n in range(6)
        ]
        names = [str(m.pointer.reference.unversioned()) for m in middles]
        start = view("DocumentReference/start.1", *names)
        graph = graph_of(documents=(start, *middles, view("DocumentReference/end.1")))
        query = ask("DocumentReference/start.1", direction=Direction.OUTGOING)
        answer = self.build([graph]).traverse(SCOPE, query)

        first_hops = sorted(
            (e for e in graph.edges if e.source == start.pointer), key=lambda e: e.edge_id
        )
        *direct, last = answer.paths
        assert [p.hops[0].edge for p in direct] == first_hops
        assert last.hops[0].edge == first_hops[0]
        reordered = replace(graph, edges=graph.edges[::-1])
        assert self.build([reordered]).traverse(SCOPE, query) == answer

    def test_limits_fail_instead_of_cutting_the_answer(self, small: CaseGraphStore) -> None:
        # request -> visit <- report -> value: three records, the last one three hops away
        kinds = (EdgeKind.ENCOUNTER, EdgeKind.RESULT)
        root = "ServiceRequest/request.1"
        exact = small.traverse(SCOPE, ask(root, *kinds, depth=3, nodes=3))
        assert [len(path.hops) for path in exact.paths] == [1, 2, 3]
        for depth, nodes in ((2, 3), (3, 2)):
            with pytest.raises(TraversalLimitError) as caught:
                small.traverse(SCOPE, ask(root, *kinds, depth=depth, nodes=nodes))
            assert "request" not in str(caught.value)

    def test_root_may_name_the_version_held_and_no_other(self, small: CaseGraphStore) -> None:
        plain = small.traverse(SCOPE, ask("Encounter/visit.1"))
        assert plain.root == VISIT.pointer
        assert small.traverse(SCOPE, ask("Encounter/visit.1/_history/1")) == plain
        with pytest.raises(NotFoundError):
            small.traverse(SCOPE, ask("Encounter/visit.1/_history/2"))

    def test_record_without_edges_is_a_root_with_no_paths(self) -> None:
        alone = view("ServiceRequest/request.1")
        answer = self.build([graph_of(request=alone)]).traverse(SCOPE, ask())
        assert answer == Traversal(alone.pointer, ())

    def test_unresolved_target_is_an_end_point(self) -> None:
        # Both documents name a request that the case does not hold.
        first = view("DocumentReference/a.1", "ServiceRequest/other.1")
        second = view("DocumentReference/b.1", "ServiceRequest/other.1")
        store = self.build([graph_of(documents=(first, second))])
        answer = store.traverse(SCOPE, ask("DocumentReference/a.1"))
        assert reached(answer) == {"ServiceRequest/other.1"}
        with pytest.raises(NotFoundError):
            store.traverse(SCOPE, ask("ServiceRequest/other.1"))

    def test_link_to_another_version_does_not_reach_the_one_held(self) -> None:
        report = view("DiagnosticReport/report.1", "Observation/value.1/_history/2")
        store = self.build([graph_of(report, VALUE)])
        answer = store.traverse(SCOPE, ask("DiagnosticReport/report.1"))
        assert [str(p.end) for p in answer.paths] == ["Observation/value.1/_history/2"]

    @pytest.mark.security
    def test_shared_record_is_an_end_point_even_when_the_case_holds_it(self) -> None:
        doctor = view("Practitioner/doctor.1")
        other = view("DocumentReference/form.2", "Practitioner/doctor.1")
        store = self.build([graph_of(doctor, documents=(FORM, other))])
        answer = store.traverse(
            SCOPE, ask("DocumentReference/form.1", EdgeKind.DOCUMENT_PRACTITIONER)
        )
        assert reached(answer) == {"Practitioner/doctor.1"}
        with pytest.raises(NotFoundError):
            store.traverse(SCOPE, ask("Practitioner/doctor.1"))

    @pytest.mark.security
    def test_patients_who_share_a_practitioner_stay_apart(self) -> None:
        contexts = list(corpus_contexts("train"))
        graphs = [derive_case_graph(c) for c in contexts]
        patients_of: dict[str, set[str]] = {}
        for graph in graphs:
            for edge in graph.edges:
                if edge.kind is EdgeKind.DOCUMENT_PRACTITIONER:
                    patients_of.setdefault(str(edge.target), set()).add(graph.patient_id)
        assert len(patients_of["Practitioner/prac.alpha.01"]) == 3

        store = self.build(graphs)
        for context in contexts:
            request = context.request.pointer.reference
            scope = CaseScope(context.scope, request.resource_id.replace(".", "_"), context.as_of)
            answer = store.traverse(scope, ask(str(request)))
            views = (context.request, *context.resources, *context.documents)
            held = {v.pointer for v in views}
            assert len(answer.paths) >= len(held) - 1
            for path in answer.paths:
                for hop in path.hops:
                    assert hop.edge.source in held
                    assert hop.edge.patient_id == context.scope.patient_id
                    assert hop.edge.tenant_id == context.scope.tenant_id

    @pytest.mark.security
    def test_later_record_is_reached_only_at_its_own_point_in_time(self) -> None:
        late = replace(
            VALUE, pointer=replace(VALUE.pointer, recorded_at=AS_OF + timedelta(hours=1))
        )
        later = replace(SCOPE, as_of=LATER)
        before = graph_of(VISIT, view("DiagnosticReport/report.1", "Encounter/visit.1"))
        after = graph_of(VISIT, REPORT, late, scope=later)
        store = self.build([after, before])
        query = ask("DiagnosticReport/report.1", EdgeKind.RESULT)
        assert reached(store.traverse(SCOPE, query)) == set()
        assert reached(store.traverse(later, query)) == {"Observation/value.1"}

    def test_same_instant_in_another_time_zone_is_the_same_case(
        self, small: CaseGraphStore
    ) -> None:
        local = replace(SCOPE, as_of=AS_OF.astimezone(timezone(timedelta(hours=-3))))
        assert small.traverse(local, ask()) == small.traverse(SCOPE, ask())

    @pytest.mark.security
    def test_missing_and_foreign_cases_give_the_same_answer(self, small: CaseGraphStore) -> None:
        attempts = [
            (replace(SCOPE, patient=FhirScope("reviewer", "tenant_two", "patient_1")), ask()),
            (replace(SCOPE, patient=FhirScope("reviewer", "tenant_one", "patient_2")), ask()),
            (replace(SCOPE, request_id="request_2"), ask()),
            (replace(SCOPE, as_of=LATER), ask()),
            (SCOPE, ask("Observation/absent.1")),
            (SCOPE, ask("Patient/patient.2")),
        ]
        errors = set()
        for scope, query in attempts:
            with pytest.raises(NotFoundError) as caught:
                small.traverse(scope, query)
            errors.add((caught.value.code, caught.value.message))
        assert len(errors) == 1
