"""What the graph adds to the flat context, in counts. ``confirmation`` is not read here."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import PatientContext
from tests.agents import graph_comparison
from tests.agents.graph_comparison import (
    Question,
    Score,
    form_questions,
    multi_hop_questions,
    score,
    totals,
)
from tests.agents.test_graph_derivation import corpus_contexts


def test_forms_need_the_link_to_the_request_but_not_a_graph() -> None:
    train = totals(form_questions(DatasetSplit.TRAIN))
    assert train.pop("whole context") == Score(12, 0, 9, 9, extra=200)
    assert set(train.values()) == {Score(12, 12, 9, 9)}

    selection = totals(form_questions(DatasetSplit.SELECTION))
    assert selection == {
        "whole context": Score(3, 0, 1, 1, extra=58),
        "fields": Score(3, 2, 1, 1, extra=1),
        "newest by fields": Score(3, 2, 1, 1, extra=1),
        "fields and one link": Score(3, 3, 1, 1),
        "graph": Score(3, 3, 1, 1),
    }


def test_questions_with_more_than_one_hop_need_the_graph() -> None:
    assert totals(multi_hop_questions()) == {
        "whole context": Score(6, 0, 18, 15, extra=106),
        "fields": Score(6, 0, 18, 15, extra=29),
        "fields and one link": Score(6, 3, 18, 7, extra=1),
        "graph": Score(6, 6, 18, 18),
    }


def scored(request: str, *references: str) -> Score:
    (context,) = (
        c
        for c in corpus_contexts(DatasetSplit.TRAIN)
        if c.request.pointer.reference.resource_id == request
    )
    return score(Question(context, set(), {"any": set(references)}), "any")


@pytest.mark.security
def test_a_wrong_record_would_be_counted() -> None:
    """Without this, the zeros of the comparison could come from a count that never works."""
    own = "DocumentReference/doc.syn.001.01/_history/1"
    one = Score(questions=1, extra=1)
    assert scored("req.syn.001", own) == one
    other_patient = "DocumentReference/doc.syn.003.01/_history/1"
    assert scored("req.syn.001", other_patient) == replace(one, wrong_patient=1)
    not_known_yet = "DocumentReference/doc.syn.002.01/_history/1"
    assert scored("req.syn.001", not_known_yet) == replace(one, wrong_date=1)
    assert scored("req.syn.002", not_known_yet) == one


def test_a_replaced_version_would_be_counted() -> None:
    old, new = next(
        list(versions)
        for versions in graph_comparison._versions().values()
        if len({v.recorded_at for v in versions.values()}) == 2
    )
    owner = graph_comparison._versions()[old.partition("/_history/")[0]]
    moment = max(v.recorded_at for v in owner.values())
    context = next(iter(corpus_contexts(DatasetSplit.TRAIN)))
    for as_of, wrong in ((moment, old), (min(v.recorded_at for v in owner.values()), new)):
        question = Question(replace(context, as_of=as_of), set(), {"any": {old, new}})
        assert score(question, "any").wrong_date == 1
        alone = Question(replace(context, as_of=as_of), set(), {"any": {wrong}})
        assert score(alone, "any").wrong_date == 1


@pytest.mark.security
def test_a_record_of_another_tenant_would_be_counted() -> None:
    context = next(iter(corpus_contexts(DatasetSplit.TRAIN)))
    own = {"any": {str(context.request.pointer.reference)}}
    assert score(Question(context, set(), own), "any").wrong_patient == 0
    # The patient has the same ID, so only the tenant is different.
    elsewhere = replace(context, scope=replace(context.scope, tenant_id="tenant_other"))
    assert score(Question(elsewhere, set(), own), "any").wrong_patient == 1


def test_newest_by_fields_leaves_an_older_form_out(monkeypatch: pytest.MonkeyPatch) -> None:
    original = next(q for q in form_questions(DatasetSplit.TRAIN) if q.gold)
    (gold,) = original.gold
    form = next(d for d in original.context.documents if str(d.pointer.reference) == gold)
    assert form.pointer.effective_at is not None
    pointer = replace(
        form.pointer,
        reference=replace(form.pointer.reference, resource_id="doc.older"),
        effective_at=form.pointer.effective_at - timedelta(seconds=1),
    )
    older = replace(form, pointer=pointer)
    context = replace(original.context, documents=(older, *original.context.documents))
    monkeypatch.setattr(graph_comparison, "corpus_contexts", lambda _: _with(context))
    changed = next(q for q in form_questions(DatasetSplit.TRAIN) if q.context is context and q.gold)
    assert changed.answers["fields"] == {gold, str(pointer.reference)}
    assert changed.answers["newest by fields"] == {gold}


def test_one_link_counts_a_link_that_names_a_version() -> None:
    context = next(iter(corpus_contexts(DatasetSplit.TRAIN)))
    request = context.request.pointer.reference
    linked = graph_comparison._one_link(context, request)
    versioned = tuple(
        replace(
            d,
            links=tuple(
                request if k.unversioned() == request.unversioned() else k for k in d.links
            ),
        )
        for d in context.documents
    )
    assert versioned != context.documents
    assert graph_comparison._one_link(replace(context, documents=versioned), request) == linked


def _with(changed: PatientContext) -> list[PatientContext]:
    """The contexts of ``train``, with one of them replaced."""
    same = changed.request.pointer.reference
    return [
        changed if c.request.pointer.reference == same else c
        for c in corpus_contexts(DatasetSplit.TRAIN)
    ]


def test_the_held_out_split_stays_closed() -> None:
    with pytest.raises(ValidationError, match="held out"):
        next(form_questions(DatasetSplit.TEST))
