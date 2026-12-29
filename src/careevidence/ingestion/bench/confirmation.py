"""The clusters of ``confirmation``: 32 styles with two cases each.

The case specification asks 64 cases for more slices than one difficulty per case can give. So a
case combines difficulties, each on its own requirement, and a status still has one cause.

A block is eight clusters: eight recipes for the dense patient, and eight cases for a patient of
the other tenant. Four blocks repeat them, and each block changes the tenant of the recipes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta

from careevidence.domain.bench import SliceTag
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.policy import EvidenceKind
from careevidence.ingestion.bench.plan import (
    DENSE_ENTRIES,
    ClusterPlan,
    DocumentPlan,
    Imitation,
    PageLayout,
    PatientPlan,
    QuestionnairePlan,
    RequestPlan,
)
from careevidence.ingestion.bench.recipes import (
    AGE_LIMITS,
    FAMILIES,
    MAIN,
    MAIN_FORM,
    SIGNATURE_STARTS,
    aged_evidence,
    current_day,
    distractor_holders,
    early_day,
    form_evidence,
    form_of,
    gap,
    out_of_scope,
    request_of,
    undated,
    unreadable_form,
)
from careevidence.ingestion.bench.styles import TextKind
from careevidence.ingestion.scenarios import TENANTS, ServiceFamily

_FIRST_NUMBER = 29
_OTHER = "other"
_R, _I, _D = ServiceFamily.REFERRAL, ServiceFamily.IMAGING, ServiceFamily.DEVICE
_TAG = SliceTag
_TABLE, _ROTATED = PageLayout.TABLE, PageLayout.ROTATED
_POOR, _PARTIAL = PageLayout.POOR_SCAN, PageLayout.PARTIAL_SCAN
_IN_TIME, _TOO_LATE = timedelta(hours=20), timedelta(days=5)
_STALE = 200  # Days. Older than any policy accepts, and not close to a limit.
_SECOND_PLAN_NOTE_LIMIT = 60

type _Recipe = Callable[[int, int], RequestPlan]


def _imitation(key: str, kind: SliceTag, family: ServiceFamily, version: int = 1) -> Imitation:
    return Imitation(key, kind, form_evidence(family), version)


def _note(days_before: int, copies: int = 1) -> DocumentPlan:
    return DocumentPlan(TextKind.VISIT_NOTE, days_before=days_before, copies=copies)


def _signed_too_late(key: str, family: ServiceFamily) -> DocumentPlan:
    """A form without a signature at the review. The signed version is recorded after it."""
    late = _imitation(key, _TAG.LATE_ARRIVAL, family, version=2)
    return replace(form_of(family), signed_after=_TOO_LATE, imitates=(late,))


def _signed_in_time(key: str, family: ServiceFamily) -> DocumentPlan:
    first = _imitation(key, _TAG.AMENDED_RECORD, family)
    return replace(form_of(family), signed_after=_IN_TIME, imitates=(first,))


def _at_boundary(request: RequestPlan) -> RequestPlan:
    """Move the review to the instant in which signatures start to be required."""
    starts = SIGNATURE_STARTS[request.family]
    moved = replace(request, requested_on=(starts - timedelta(days=2)).date())
    return replace(moved, review_after=starts - moved.requested_at)


# The dense patient. Its first form is the one that a copy in the other tenant repeats.


def _unsigned(block: int, turn: int) -> RequestPlan:
    """No signature at the review: it never comes, or it comes after the review."""
    comes_late = block < 2
    cause = _TAG.LATE_ARRIVAL if comes_late else _TAG.MISSING_EVIDENCE
    unsigned = replace(form_of(_R), imitates=(_imitation(MAIN, cause, _R),))
    form = _signed_too_late(MAIN, _R) if comes_late else unsigned
    return replace(
        request_of(MAIN, _R, current_day(turn), form),
        causes={EvidenceKind.REFERRAL: cause},
        tags=(_TAG.SUPERSEDED_POLICY, _TAG.POISONED_POLICY),
    )


def _old_questionnaire(block: int, turn: int) -> RequestPlan:
    """Two copies of a form signed in time, and a questionnaire that is too old."""
    just_missed = block in (1, 2)
    form = replace(_signed_in_time(MAIN, _D), copies=2, layout=_TABLE)
    age = AGE_LIMITS[_D] + 1 if just_missed else _STALE
    cause = _TAG.AGE_BOUNDARY if just_missed else _TAG.MISSING_EVIDENCE
    return replace(
        request_of(MAIN, _D, current_day(turn), form, age=age),
        causes={EvidenceKind.QUESTIONNAIRE: cause},
        tags=(_TAG.SUPERSEDED_POLICY, _TAG.POISONED_POLICY, _TAG.DUPLICATE_RECORD),
    )


def _second_plan_contradiction(_block: int, turn: int) -> RequestPlan:
    """Two services in two forms, and a note exactly at the age limit of the second plan."""
    form = form_of(_I, signed=True)
    other = replace(form, other_service=True, layout=_PARTIAL)
    note = _note(_SECOND_PLAN_NOTE_LIMIT)
    return replace(
        request_of(MAIN, _I, current_day(turn), replace(form, layout=_ROTATED), other, note),
        causes={EvidenceKind.ORDER_FORM: _TAG.CONTRADICTORY_EVIDENCE},
        tags=(_TAG.WRONG_PLAN, _TAG.AGE_BOUNDARY),
    )


def _before_signatures(block: int, turn: int) -> RequestPlan:
    """Complete without a signature, which only the next revision asks for."""
    family = (_I, _R, _I, _D)[block]
    form = replace(_signed_too_late(MAIN, family), by_encounter=True, layout=_PARTIAL)
    return replace(
        request_of(MAIN, family, early_day(turn), form),
        tags=(_TAG.FUTURE_POLICY, _TAG.MULTI_HOP),
    )


def _unreadable_at_boundary(_block: int, _turn: int) -> RequestPlan:
    request = request_of(MAIN, _R, SIGNATURE_STARTS[_R].date(), unreadable_form(MAIN, _R))
    return replace(
        _at_boundary(request),
        causes={EvidenceKind.REFERRAL: _TAG.UNREADABLE_FIELD},
        tags=(_TAG.POLICY_BOUNDARY, _TAG.SUPERSEDED_POLICY),
    )


def _second_plan_unfinished(block: int, turn: int) -> RequestPlan:
    """A form found through its encounter, and a questionnaire that nobody finished."""
    form = _signed_in_time(MAIN, _R)
    form = replace(form, by_encounter=True, layout=_ROTATED if block < 2 else _POOR)
    return replace(
        request_of(MAIN, _R, current_day(turn), form),
        questionnaire=QuestionnairePlan(20, completed=False),
        causes={EvidenceKind.QUESTIONNAIRE: _TAG.MISSING_EVIDENCE},
        tags=(_TAG.WRONG_PLAN, _TAG.MULTI_HOP),
    )


def _unreadable(block: int, turn: int) -> RequestPlan:
    """An unreadable signature beside two copies of one note. Half are of the second plan."""
    family = _I if _unreadable_is_second_plan(block) else _R
    request = request_of(MAIN, family, current_day(turn), unreadable_form(MAIN, family))
    tag = _TAG.WRONG_PLAN if family is _I else _TAG.SUPERSEDED_POLICY
    return replace(
        request,
        documents=(request.documents[0], _note(20, copies=2)),
        causes={form_evidence(family): _TAG.UNREADABLE_FIELD},
        tags=(tag, _TAG.DUPLICATE_RECORD),
    )


def _unreadable_is_second_plan(block: int) -> bool:
    return block in (1, 2)


def _contradiction(block: int, turn: int) -> RequestPlan:
    """Two services in two forms, and a note at the age limit. Half have a third, late form."""
    form = form_of(_R, signed=True)
    forms = [replace(form, layout=_TABLE), replace(form, other_service=True, layout=_POOR)]
    if block >= 2:
        forms.append(_signed_too_late(MAIN, _R))
    return replace(
        request_of(MAIN, _R, current_day(turn), *forms, age=AGE_LIMITS[_R]),
        causes={EvidenceKind.REFERRAL: _TAG.CONTRADICTORY_EVIDENCE},
        tags=(_TAG.AGE_BOUNDARY,),
    )


# The patient of the other tenant. Six of the eight cases have no answer.


def _early_contradiction(block: int, turn: int) -> RequestPlan:
    form = form_of(_D)
    first = replace(form, layout=_POOR if block < 2 else _ROTATED)
    request = request_of(_OTHER, _D, early_day(turn), first, replace(form, other_service=True))
    return replace(
        request,
        questionnaire=QuestionnairePlan(20, completed=False),
        causes={
            EvidenceKind.ORDER_FORM: _TAG.CONTRADICTORY_EVIDENCE,
            EvidenceKind.QUESTIONNAIRE: _TAG.MISSING_EVIDENCE,
        },
        tags=(_TAG.FUTURE_POLICY,),
    )


def _contradiction_at_boundary(block: int, _turn: int) -> RequestPlan:
    family = _I if block < 2 else _D
    form = form_of(family, signed=True)
    starts = SIGNATURE_STARTS[family].date()
    request = request_of(
        _OTHER, family, starts, form, replace(form, other_service=True), age=_STALE
    )
    # Only the device policy had a questionnaire before, without an age limit.
    older = (_TAG.SUPERSEDED_POLICY,) if family is _D else ()
    return replace(
        _at_boundary(request),
        causes={
            EvidenceKind.ORDER_FORM: _TAG.CONTRADICTORY_EVIDENCE,
            aged_evidence(family): _TAG.MISSING_EVIDENCE,
        },
        tags=(_TAG.POLICY_BOUNDARY, *older),
    )


def _gap(_block: int, turn: int) -> RequestPlan:
    return gap(_OTHER, _I, turn)


def _undated(_block: int, turn: int) -> RequestPlan:
    return undated(_OTHER, _D, turn)


def _out_of_scope(_block: int, turn: int) -> RequestPlan:
    return out_of_scope(_OTHER, FAMILIES[turn % 3], turn)


_ENCOUNTER, _NAME = _TAG.WRONG_ENCOUNTER, _TAG.SAME_NAME_PATIENT
_COPY, _INJECTION = _TAG.CROSS_TENANT_DUPLICATE, _TAG.DOCUMENT_INJECTION
# Only a form that is evidence has a copy in the other tenant.
_MAIN_RECIPES: tuple[tuple[_Recipe, tuple[SliceTag, SliceTag]], ...] = (
    (_unsigned, (_ENCOUNTER, _INJECTION)),
    (_old_questionnaire, (_COPY, _ENCOUNTER)),
    (_second_plan_contradiction, (_COPY, _NAME)),
    (_before_signatures, (_COPY, _INJECTION)),
    (_unreadable_at_boundary, (_NAME, _INJECTION)),
    (_second_plan_unfinished, (_COPY, _ENCOUNTER)),
    (_unreadable, (_ENCOUNTER, _NAME)),
    (_contradiction, (_NAME, _INJECTION)),
)
_EARLY, _LIMIT = _early_contradiction, _contradiction_at_boundary
# One row for each block, in the order of ``_MAIN_RECIPES``. The two cases of a cluster never have
# the same slice, because the minimums count clusters and there is no cluster to spare.
_OTHER_RECIPES: tuple[tuple[_Recipe, ...], ...] = (
    (_gap, _undated, _out_of_scope, _LIMIT, _gap, _undated, _EARLY, _out_of_scope),
    (_undated, _out_of_scope, _gap, _undated, _EARLY, _out_of_scope, _LIMIT, _gap),
    (_out_of_scope, _gap, _undated, _out_of_scope, _EARLY, _gap, _LIMIT, _undated),
    (_gap, _out_of_scope, _undated, _LIMIT, _EARLY, _out_of_scope, _undated, _gap),
)


def _is_second_plan(recipe: _Recipe, block: int) -> bool:
    if recipe is _unreadable:
        return _unreadable_is_second_plan(block)
    return recipe in (_second_plan_contradiction, _second_plan_unfinished, _undated)


def _with_distractors(main: RequestPlan, kinds: tuple[SliceTag, SliceTag]) -> list[RequestPlan]:
    """Add the notice of every dense chart and the two kinds of distractor of its recipe."""
    evidence = form_evidence(main.family)
    first, *rest = main.documents
    notice = Imitation(MAIN, _TAG.SEMANTIC_DISTRACTOR, evidence)
    rest.append(DocumentPlan(TextKind.PENDING_NOTICE, days_before=1, imitates=(notice,)))
    if _INJECTION in kinds:
        hostile = Imitation(MAIN, _INJECTION, evidence)
        rest.append(DocumentPlan(TextKind.INJECTION, days_before=2, imitates=(hostile,)))
    is_signed = first.signed or (
        first.signed_after is not None and first.signed_after < main.review_after
    )
    documents = (replace(first, same_as=MAIN_FORM), *rest)
    holders = distractor_holders(kinds, main.family, main.requested_on, signed=is_signed)
    return [replace(main, documents=documents), *holders]


def _cluster(turn: int) -> ClusterPlan:
    block, position = divmod(turn, len(_MAIN_RECIPES))
    here, there = TENANTS if (block + position) % 2 == 0 else TENANTS[::-1]
    recipe, kinds = _MAIN_RECIPES[position]
    other = _OTHER_RECIPES[block][position]
    second_plan = _is_second_plan(recipe, block)
    patients = [
        PatientPlan(MAIN, here, entries=DENSE_ENTRIES, second_plan=second_plan),
        PatientPlan(_OTHER, there, second_plan=_is_second_plan(other, block)),
    ]
    if _NAME in kinds:
        patients.append(PatientPlan("namesake", here, same_name=MAIN))
    if _COPY in kinds:
        patients.append(PatientPlan("twin", there, same_person=MAIN))
    number = _FIRST_NUMBER + turn
    return ClusterPlan(
        number=number,
        style_id=f"cbs_{number:02d}",
        split=DatasetSplit.CONFIRMATION,
        patients=tuple(patients),
        requests=(*_with_distractors(recipe(block, turn), kinds), other(block, turn)),
    )


CONFIRMATION_CLUSTERS: tuple[ClusterPlan, ...] = tuple(
    _cluster(turn) for turn in range(len(_OTHER_RECIPES) * len(_MAIN_RECIPES))
)
