"""Policy requirements become ordered questions, and nothing they ask is lost."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import grimp
import pytest

from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.memory import InMemoryCaseGraphStore
from careevidence.agents.graph.model import EdgeKind
from careevidence.agents.graph.ports import CaseScope, Direction, TraversalQuery
from careevidence.agents.planning import decompose as rules
from careevidence.agents.planning.decompose import decompose
from careevidence.agents.planning.model import (
    DateLimit,
    EvidenceSource,
    NoEffectivePolicy,
    RequirementPlan,
    SubQuestion,
)
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import (
    PatientContext,
    ResourceView,
    from_fhir_id,
)
from careevidence.domain.policy import (
    EvidenceKind,
    PolicyFamily,
    PolicyRequirement,
    PolicyRevision,
)
from careevidence.ingestion import fhir_builder
from careevidence.ingestion.policies import load_policy_registry
from tests.agents.test_graph_derivation import FIXTURES, corpus_contexts

REQUESTED = datetime(2026, 5, 10, 14, tzinfo=UTC)
AS_OF = REQUESTED + timedelta(days=2)
START = datetime(2026, 1, 1, tzinfo=UTC)
SECOND = timedelta(seconds=1)
POLICIES = "data/policies"


def family(*requirements: PolicyRequirement, **revision: Any) -> PolicyFamily:
    dates = {"effective_from": START, "effective_to": None, **revision}
    return PolicyFamily(
        "policy", "Policy", (PolicyRevision("v1", requirements=requirements, **dates),)
    )


def need(kind: EvidenceKind, name: str = "need", **limits: Any) -> PolicyRequirement:
    return PolicyRequirement(name, f"Text of {name}.", kind, **limits)


def plan(*requirements: PolicyRequirement) -> RequirementPlan:
    result = decompose(family(*requirements), requested_at=REQUESTED, as_of=AS_OF)
    assert isinstance(result, RequirementPlan)
    return result


def test_questions_follow_the_order_of_the_policy() -> None:
    result = plan(
        need(EvidenceKind.QUESTIONNAIRE, "third"),
        need(EvidenceKind.ORDER_FORM, "first"),
        need(EvidenceKind.COVERAGE_RECORD, "second"),
    )
    assert [(q.requirement_id, q.source) for q in result.questions] == [
        ("third", EvidenceSource.FHIR),
        ("first", EvidenceSource.GRAPH),
        ("first", EvidenceSource.DOCUMENT_SEARCH),
        ("second", EvidenceSource.FHIR),
    ]
    assert (result.policy_id, result.revision) == ("policy", "v1")
    assert result.questions[0].description == "Text of third."


@pytest.mark.parametrize("kind", EvidenceKind)
def test_every_kind_of_evidence_has_a_route_that_works_today(kind: EvidenceKind) -> None:
    assert any(q.is_available for q in plan(need(kind)).questions)


def test_kind_without_a_route_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    routes = {k: v for k, v in rules._ROUTES.items() if k is not EvidenceKind.REFERRAL}
    monkeypatch.setattr(rules, "_ROUTES", routes)
    with pytest.raises(ValidationError):
        plan(need(EvidenceKind.COVERAGE_RECORD, "a"), need(EvidenceKind.REFERRAL, "b"))


def test_document_search_stays_in_the_plan_as_unavailable() -> None:
    graph, search = plan(need(EvidenceKind.REFERRAL, signature_required=True)).questions
    assert (graph.source, graph.is_available) == (EvidenceSource.GRAPH, True)
    assert (search.source, search.is_available) == (EvidenceSource.DOCUMENT_SEARCH, False)
    assert graph.edge_kinds == {EdgeKind.RELATED_REQUEST}
    assert search.edge_kinds == frozenset()
    assert graph.signature_required
    assert search.signature_required


def test_no_policy_in_force_is_an_explicit_result() -> None:
    form = need(EvidenceKind.ORDER_FORM)
    ended = family(form, effective_to=AS_OF)
    assert decompose(ended, requested_at=REQUESTED, as_of=AS_OF) == NoEffectivePolicy(
        "policy", AS_OF, ()
    )
    draft = family(form, effective_from=None)
    assert decompose(draft, requested_at=REQUESTED, as_of=AS_OF) == NoEffectivePolicy(
        "policy", AS_OF, ("v1",)
    )


def test_revision_is_the_one_in_force_at_the_review_and_not_at_the_request() -> None:
    old = PolicyRevision("old", START, AS_OF, (need(EvidenceKind.COVERAGE_RECORD),))
    new = PolicyRevision("new", AS_OF, None, (need(EvidenceKind.QUESTIONNAIRE),))
    policy = PolicyFamily("policy", "Policy", (old, new))
    before = decompose(policy, requested_at=REQUESTED, as_of=AS_OF - SECOND)
    at = decompose(policy, requested_at=REQUESTED, as_of=AS_OF)
    assert isinstance(before, RequirementPlan)
    assert isinstance(at, RequirementPlan)
    assert (before.revision, at.revision) == ("old", "new")


@pytest.mark.parametrize("kind", [k for k in EvidenceKind if k is not EvidenceKind.COVERAGE_RECORD])
def test_age_limit_counts_from_the_request_and_includes_both_ends(kind: EvidenceKind) -> None:
    for question in plan(need(kind, max_age_days=30)).questions:
        limit = question.date_limit
        assert limit is not None
        oldest = REQUESTED - timedelta(days=30)
        assert limit.allows(oldest)
        assert not limit.allows(oldest - SECOND)
        assert limit.allows(REQUESTED)
        assert not limit.allows(REQUESTED + SECOND)
        assert not limit.allows(None)


def test_record_without_an_age_limit_still_comes_before_the_request() -> None:
    (question,) = plan(need(EvidenceKind.DIAGNOSTIC_REPORT)).questions
    assert question.date_limit == DateLimit(None, REQUESTED)
    assert question.date_limit.allows(START - timedelta(days=9999))
    assert not question.date_limit.allows(REQUESTED + SECOND)


def test_form_is_tied_to_the_request_by_its_link_and_not_by_date() -> None:
    assert {q.date_limit for q in plan(need(EvidenceKind.ORDER_FORM)).questions} == {None}


def test_coverage_is_asked_for_the_day_of_the_request_in_utc() -> None:
    late = datetime(2026, 5, 10, 22, tzinfo=timezone(timedelta(hours=-3)))
    result = decompose(family(need(EvidenceKind.COVERAGE_RECORD)), requested_at=late, as_of=AS_OF)
    assert isinstance(result, RequirementPlan)
    (question,) = result.questions
    assert (question.active_on, question.date_limit) == (date(2026, 5, 11), None)


@pytest.mark.parametrize(
    "requirement",
    [
        need(EvidenceKind.COVERAGE_RECORD, max_age_days=30),
        need(EvidenceKind.COVERAGE_RECORD, signature_required=True),
        need(EvidenceKind.QUESTIONNAIRE, signature_required=True),
        need(EvidenceKind.DIAGNOSTIC_REPORT, signature_required=True),
    ],
)
def test_condition_that_no_route_checks_is_an_error(requirement: PolicyRequirement) -> None:
    with pytest.raises(ValidationError):
        plan(requirement)


def test_dates_need_a_time_zone_and_the_request_comes_first() -> None:
    policy = family(need(EvidenceKind.QUESTIONNAIRE))
    naive = REQUESTED.replace(tzinfo=None)
    for requested_at, as_of in ((naive, AS_OF), (REQUESTED, naive), (AS_OF + SECOND, AS_OF)):
        with pytest.raises(ValidationError):
            decompose(policy, requested_at=requested_at, as_of=as_of)
    same_moment = decompose(policy, requested_at=AS_OF, as_of=AS_OF)
    assert isinstance(same_moment, RequirementPlan)


def test_values_refuse_what_does_not_make_sense() -> None:
    graph, search = plan(need(EvidenceKind.REFERRAL)).questions
    with pytest.raises(ValidationError):
        replace(graph, edge_kinds=frozenset())
    with pytest.raises(ValidationError):
        replace(search, edge_kinds=graph.edge_kinds)
    with pytest.raises(ValidationError):
        RequirementPlan("policy", "v1", ())
    with pytest.raises(ValidationError):
        DateLimit(REQUESTED, REQUESTED - SECOND)
    naive = REQUESTED.replace(tzinfo=None)
    for not_before, not_after in ((None, naive), (naive, REQUESTED)):
        with pytest.raises(ValidationError):
            DateLimit(not_before, not_after)


def test_codes_are_those_of_the_synthetic_records() -> None:
    assert (
        rules.REFERRAL_FORM,
        rules.ORDER_FORM,
        rules.VISIT_NOTE,
        rules.PRIOR_IMAGING_REPORT,
    ) == (
        fhir_builder.REFERRAL_FORM_CODE,
        fhir_builder.ORDER_FORM_CODE,
        fhir_builder.VISIT_NOTE_CODE,
        fhir_builder.PRIOR_REPORT_CODE,
    )


@pytest.mark.security
def test_agents_cannot_import_the_labels_or_the_scenarios() -> None:
    graph = grimp.build_graph("careevidence", cache_dir=None)
    used = graph.find_upstream_modules("careevidence.agents", as_package=True)
    assert "careevidence.domain.policy" in used
    assert not {name for name in used if name.startswith("careevidence.ingestion")}


def answer(context: PatientContext, question: SubQuestion) -> set[str]:
    """Look one question up in the records of a case, with nothing but what it says."""
    views = (*context.resources, *context.documents)
    if question.source is EvidenceSource.GRAPH:
        request = context.request.pointer.reference
        store = InMemoryCaseGraphStore([derive_case_graph(context)])
        scope = CaseScope(context.scope, from_fhir_id(request.resource_id), context.as_of)
        query = TraversalQuery(request, question.edge_kinds, Direction.INCOMING, 1, 50)
        linked = {path.end for path in store.traverse(scope, query).paths}
        views = tuple(v for v in views if v.pointer.reference in linked)
    return {str(v.pointer.reference) for v in views if _satisfies(v, question)}


def _satisfies(view: ResourceView, question: SubQuestion) -> bool:
    values = dict(view.attributes)
    active = question.active_on
    return (
        view.pointer.reference.resource_type is question.record_type
        and question.record_code in {None, values.get("code")}
        and (question.date_limit is None or question.date_limit.allows(view.pointer.effective_at))
        and (
            active is None
            or date.fromisoformat(values["start"]) <= active <= date.fromisoformat(values["end"])
        )
        and (not question.signature_required or values["signed"] == "true")
    )


@pytest.mark.parametrize("split", ["train", "selection"])
def test_available_questions_find_exactly_the_evidence_of_each_case(split: str) -> None:
    """Only the labels of these two splits are read. ``test`` stays closed."""
    lines = (FIXTURES / "oracle" / f"{split}.jsonl").read_text("utf-8").splitlines()
    labels = {(c["tenant_id"], c["request_id"]): c for c in map(json.loads, lines)}
    policies = load_policy_registry(Path(__file__).parents[2] / POLICIES)
    checked = 0
    for context in corpus_contexts(split):
        request = context.request.pointer
        label = labels.pop((context.scope.tenant_id, from_fhir_id(request.reference.resource_id)))
        assert request.effective_at is not None
        result = decompose(
            policies.get(label["policy_id"]),
            requested_at=request.effective_at,
            as_of=context.as_of,
        )
        if label["policy_revision"] is None:
            assert isinstance(result, NoEffectivePolicy)
            continue
        assert isinstance(result, RequirementPlan)
        assert result.revision == label["policy_revision"]
        expected = {
            e["requirement_id"]: {g["reference"] for g in e["gold_evidence"]}
            for e in label["expected_requirements"]
        }
        found = {q.requirement_id: answer(context, q) for q in result.questions if q.is_available}
        assert found == expected
        checked += len(expected)
    assert not labels
    assert checked > 0
