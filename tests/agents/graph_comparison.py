"""Compare the flat context with the case graph on the same questions (H4 T9).

``python -m tests.agents.graph_comparison train selection`` prints the counts. The test suite runs
only these two splits. ``confirmation`` is read by hand, once, after the methods below are fixed.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import astuple, dataclass, fields, replace
from datetime import datetime
from functools import cache
from pathlib import Path

from careevidence.adapters.fhir.projection import owner_of, project
from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.memory import InMemoryCaseGraphStore
from careevidence.agents.graph.model import EdgeKind
from careevidence.agents.graph.ports import CaseScope, Direction, TraversalQuery
from careevidence.agents.planning.decompose import decompose
from careevidence.agents.planning.model import EvidenceSource, NoEffectivePolicy, SubQuestion
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.fhir import (
    FhirReference,
    PatientContext,
    ResourceType,
    ResourceView,
    from_fhir_id,
)
from careevidence.evaluation.cases import load_cases
from careevidence.ingestion.corpus import load_corpus
from careevidence.ingestion.policies import load_policy_registry
from tests.agents.graph_store_contract import QUESTIONS
from tests.agents.test_decomposition import answer
from tests.agents.test_graph_derivation import FIXTURES, corpus_contexts

POLICIES = Path(__file__).parents[2] / "data" / "policies"

type Answers = Mapping[str, set[str]]


@dataclass(frozen=True, slots=True)
class Score:
    """Counts over a set of questions. ``extra`` includes the wrong records."""

    questions: int = 0
    exact: int = 0  # the answer is the gold set, nothing more and nothing less
    gold: int = 0
    found: int = 0
    extra: int = 0
    wrong_patient: int = 0
    wrong_date: int = 0  # not yet recorded at ``as_of``, or already replaced by then

    def __add__(self, other: Score) -> Score:
        return Score(*(a + b for a, b in zip(astuple(self), astuple(other), strict=True)))


@dataclass(frozen=True, slots=True)
class Question:
    """One question about one case, its gold records and the answer of each method."""

    context: PatientContext
    gold: set[str]
    answers: Answers


@dataclass(frozen=True, slots=True)
class _Version:
    owner: tuple[str, str | None]
    recorded_at: datetime


@cache
def _versions() -> Mapping[str, Mapping[str, _Version]]:
    """Owner and dates of every version, from the raw records and not from the scoped reader."""
    found: dict[str, dict[str, _Version]] = defaultdict(dict)
    for bundle in load_corpus(FIXTURES / "fhir").bundles:
        for resource in bundle.resources:
            pointer, owner = project(resource).pointer, owner_of(resource)
            assert owner is not None
            found[str(pointer.reference.unversioned())][str(pointer.reference)] = _Version(
                owner, pointer.recorded_at
            )
    return found


def score(question: Question, method: str) -> Score:
    returned = question.answers[method]
    scope, as_of = question.context.scope, question.context.as_of
    wrong_patient = wrong_date = 0
    for reference in returned:
        versions = _versions()[str(FhirReference.parse(reference).unversioned())]
        tenant, patient = next(iter(versions.values())).owner
        wrong_patient += tenant != scope.tenant_id or patient not in {None, scope.patient_id}
        if reference in versions:  # a link can name a record without its version
            known = [v.recorded_at for v in versions.values() if v.recorded_at <= as_of]
            wrong_date += versions[reference].recorded_at != max(known, default=None)
    return Score(
        questions=1,
        exact=returned == question.gold,
        gold=len(question.gold),
        found=len(returned & question.gold),
        extra=len(returned - question.gold),
        wrong_patient=wrong_patient,
        wrong_date=wrong_date,
    )


def totals(questions: Iterable[Question]) -> dict[str, Score]:
    result: dict[str, Score] = {}
    for question in questions:
        for method in question.answers:
            result[method] = result.get(method, Score()) + score(question, method)
    return result


def form_questions(split: DatasetSplit) -> Iterator[Question]:
    """Requirements that the plan sends to the graph. The labels of the split are the gold."""
    contexts = {
        (c.scope.tenant_id, from_fhir_id(c.request.pointer.reference.resource_id)): c
        for c in corpus_contexts(split)
    }
    policies = load_policy_registry(POLICIES)
    for case in load_cases(FIXTURES, [split]):
        context = contexts[case.tenant_id, case.request_id]
        requested_at = context.request.pointer.effective_at
        assert requested_at is not None
        plan = decompose(
            policies.get(case.policy_id), requested_at=requested_at, as_of=context.as_of
        )
        if isinstance(plan, NoEffectivePolicy):
            continue
        gold = {
            e.requirement_id: {str(g.reference) for g in e.gold_evidence} for e in case.expected
        }
        for question in plan.questions:
            if question.source is EvidenceSource.GRAPH:
                answers = _form_answers(context, question)
                yield Question(context, gold[question.requirement_id], answers)


def _form_answers(context: PatientContext, question: SubQuestion) -> Answers:
    # The same type, code, date and signature filters, without the link to the request.
    unlinked = replace(question, source=EvidenceSource.FHIR, edge_kinds=frozenset())
    by_fields = answer(context, unlinked)
    views = [v for v in _views(context) if str(v.pointer.reference) in by_fields]
    newest = max((v.pointer.effective_at for v in views if v.pointer.effective_at), default=None)
    request = context.request.pointer.reference
    return {
        "whole context": _whole_context(context, request),
        "fields": by_fields,
        "newest by fields": _references(v for v in views if v.pointer.effective_at == newest),
        "fields and one link": by_fields & _one_link(context, request),
        "graph": answer(context, question),
    }


def multi_hop_questions() -> Iterator[Question]:
    """The hand-written questions of T2. All of them belong to ``train``."""
    contexts = {
        (c.scope.tenant_id, from_fhir_id(c.request.pointer.reference.resource_id)): c
        for c in corpus_contexts(DatasetSplit.TRAIN)
    }
    for item in QUESTIONS:
        context = contexts[item["tenant"], item["request"]]
        root = FhirReference.parse(item["root"])
        gold = {path[-1].split()[-1].replace("@", "/_history/") for path in item["paths"]}
        # The flat methods are told the record types of the answer, which favors them.
        types = {FhirReference.parse(g).resource_type for g in gold} or {ResourceType.ENCOUNTER}
        whole = _whole_context(context, root)
        store = InMemoryCaseGraphStore([derive_case_graph(context)])
        scope = CaseScope(context.scope, item["request"], context.as_of)
        query = TraversalQuery(
            root,
            frozenset(EdgeKind(kind) for kind in item["kinds"]),
            Direction(item["direction"]),
            item["max_depth"],
            200,
        )
        yield Question(
            context,
            gold,
            {
                "whole context": whole,
                "fields": _of_types(whole, types),
                "fields and one link": _of_types(_one_link(context, root), types),
                "graph": {str(path.end) for path in store.traverse(scope, query).paths},
            },
        )


def _views(context: PatientContext) -> tuple[ResourceView, ...]:
    return (context.request, *context.resources, *context.documents)


def _references(views: Iterable[ResourceView]) -> set[str]:
    return {str(v.pointer.reference) for v in views}


def _of_types(references: set[str], types: set[ResourceType]) -> set[str]:
    return {r for r in references if FhirReference.parse(r).resource_type in types}


def _whole_context(context: PatientContext, root: FhirReference) -> set[str]:
    same = root.unversioned()
    return _references(v for v in _views(context) if v.pointer.reference.unversioned() != same)


def _one_link(context: PatientContext, root: FhirReference) -> set[str]:
    """Records linked to ``root``, read from the ``links`` of the flat context."""
    same = root.unversioned()
    known = {v.pointer.reference.unversioned(): v for v in _views(context)}
    incoming = _references(v for v in known.values() if same in {k.unversioned() for k in v.links})
    outgoing = {
        str(known[link.unversioned()].pointer.reference if link.unversioned() in known else link)
        for link in known[same].links
    }
    return incoming | outgoing


def table(scores: Mapping[str, Score]) -> str:
    names = [field.name for field in fields(Score)]
    rows = [f"{'method':<22}" + "".join(f"{name:>15}" for name in names)]
    rows += [
        f"{method:<22}" + "".join(f"{value:>15}" for value in astuple(found))
        for method, found in scores.items()
    ]
    return "\n".join(rows) + "\n"


def main(arguments: list[str]) -> None:
    splits = [DatasetSplit(name) for name in arguments]
    for split in splits:
        sys.stdout.write(f"\nForms of the request, {split}\n{table(totals(form_questions(split)))}")
    if DatasetSplit.TRAIN in splits:
        sys.stdout.write(f"\nMulti-hop, train\n{table(totals(multi_hop_questions()))}")


if __name__ == "__main__":
    main(sys.argv[1:])
