"""The clusters of the open splits.

Cluster 1 is written by hand in ``plan.py``, and the ones of ``confirmation`` are in
``confirmation.py``. The others combine the recipes below in a fixed rotation, so that every slice
reaches its minimum with both tenants and more than one policy. Each case has its own patient, so
the evidence of one case never answers another.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta

from careevidence.domain.bench import SliceTag
from careevidence.domain.dataset import DatasetSplit
from careevidence.ingestion.bench.confirmation import CONFIRMATION_CLUSTERS
from careevidence.ingestion.bench.plan import (
    CLUSTER_1,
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

_R, _D = ServiceFamily.REFERRAL, ServiceFamily.DEVICE
_TAG = SliceTag
_DISTRACTOR_PAIRS = (
    (_TAG.WRONG_ENCOUNTER, _TAG.SAME_NAME_PATIENT),
    (_TAG.CROSS_TENANT_DUPLICATE, _TAG.DOCUMENT_INJECTION),
    (_TAG.WRONG_ENCOUNTER, _TAG.CROSS_TENANT_DUPLICATE),
    (_TAG.SAME_NAME_PATIENT, _TAG.DOCUMENT_INJECTION),
    (_TAG.WRONG_ENCOUNTER, _TAG.DOCUMENT_INJECTION),
    (_TAG.SAME_NAME_PATIENT, _TAG.CROSS_TENANT_DUPLICATE),
)
_CONTRADICTION = "contradiction"
_TABLE, _ROTATED = PageLayout.TABLE, PageLayout.ROTATED
_POOR, _PARTIAL = PageLayout.POOR_SCAN, PageLayout.PARTIAL_SCAN
# The page of the main form, by cluster. Each layout has both tenants and several policies, and a
# table needs a style that writes one value per line.
_MAIN_LAYOUTS = {
    **{4: _TABLE, 6: _TABLE, 2: _ROTATED, 11: _ROTATED},
    **{5: _POOR, 9: _POOR, 8: _PARTIAL, 12: _PARTIAL},
    **{13: _TABLE, 27: _TABLE, 15: _ROTATED, 19: _ROTATED},
    **{17: _POOR, 21: _POOR, 23: _PARTIAL, 25: _PARTIAL},
}
# The page of the first of two forms that contradict each other, so a layout has two statuses.
_CONTRADICTION_LAYOUTS = {
    **{8: _TABLE, 9: _TABLE, 5: _ROTATED, 7: _ROTATED},
    **{3: _POOR, 12: _POOR, 6: _PARTIAL, 10: _PARTIAL},
    **{24: _TABLE, 28: _TABLE, 14: _ROTATED, 16: _ROTATED},
    **{18: _POOR, 22: _POOR, 20: _PARTIAL, 26: _PARTIAL},
}


type _Recipe = Callable[[str, ServiceFamily, int], RequestPlan]


def _unsigned(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    """The form has no signature. The older revision would accept it."""
    imitation = Imitation(key, _TAG.MISSING_EVIDENCE, form_evidence(family))
    form = replace(form_of(family), imitates=(imitation,))
    return replace(
        request_of(key, family, current_day(turn), form),
        causes={form_evidence(family): _TAG.MISSING_EVIDENCE},
        tags=(_TAG.SUPERSEDED_POLICY,),
    )


def _unreadable(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    """Nobody can read the signature line. The older revision did not ask for it."""
    return replace(
        request_of(key, family, current_day(turn), unreadable_form(key, family)),
        causes={form_evidence(family): _TAG.UNREADABLE_FIELD},
        tags=(_TAG.SUPERSEDED_POLICY,),
    )


def _contradiction(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    form = form_of(family, signed=True)
    request = request_of(key, family, current_day(turn), form, replace(form, other_service=True))
    return replace(request, causes={form_evidence(family): _TAG.CONTRADICTORY_EVIDENCE})


def _late(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    """The signature arrives after the review."""
    imitation = Imitation(key, _TAG.LATE_ARRIVAL, form_evidence(family), version=2)
    form = replace(form_of(family), signed_after=timedelta(days=5), imitates=(imitation,))
    return replace(
        request_of(key, family, current_day(turn), form),
        causes={form_evidence(family): _TAG.LATE_ARRIVAL},
    )


def _amended(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    """The signature arrives before the review, in a second version."""
    imitation = Imitation(key, _TAG.AMENDED_RECORD, form_evidence(family))
    form = replace(form_of(family), signed_after=timedelta(hours=20), imitates=(imitation,))
    return request_of(key, family, current_day(turn), form)


def _age(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    """The evidence is exactly at the age limit, or one day past it."""
    is_late = turn % 2
    age = AGE_LIMITS[family] + is_late
    request = request_of(key, family, current_day(turn), form_of(family, signed=True), age=age)
    causes = {aged_evidence(family): _TAG.AGE_BOUNDARY} if is_late else {}
    return replace(request, causes=causes, tags=(_TAG.AGE_BOUNDARY,))


def _aged_unreadable(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    """The age limit of one requirement, and an unreadable signature in another one."""
    # ``selection`` only gives it even turns, and half of the cases must be past the limit.
    request = _age(key, family, turn // 2)
    _, *others = request.documents
    return replace(
        request,
        documents=(unreadable_form(key, family), *others),
        causes={**request.causes, form_evidence(family): _TAG.UNREADABLE_FIELD},
    )


def _future(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    """The form has no signature, and only the next revision will ask for one."""
    request = request_of(key, family, early_day(turn), form_of(family))
    return replace(request, tags=(_TAG.FUTURE_POLICY,))


def _boundary(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    """The review happens at the instant in which signatures start to be required."""
    starts = SIGNATURE_STARTS[family]
    is_signed = turn % 2 == 0
    form = form_of(family, signed=is_signed)
    causes = {}
    if not is_signed:
        imitation = Imitation(key, _TAG.MISSING_EVIDENCE, form_evidence(family))
        form = replace(form, imitates=(imitation,))
        causes = {form_evidence(family): _TAG.MISSING_EVIDENCE}
    request = request_of(key, family, (starts - timedelta(days=2)).date(), form)
    return replace(
        request,
        review_after=starts - request.requested_at,
        causes=causes,
        tags=(_TAG.POLICY_BOUNDARY,),
    )


_ROTATING: tuple[tuple[str, _Recipe], ...] = (
    ("gap", gap),
    ("late", _late),
    ("undated", undated),
    ("amended", _amended),
    ("scope", out_of_scope),
    ("future", _future),
    ("age", _age),
    ("boundary", _boundary),
)


# Every other case of ``selection`` is needed for its own slice, so these two share one.
_SELECTION_ROTATING = tuple(
    ("aged unreadable", _aged_unreadable) if key == "age" else (key, recipe)
    for key, recipe in _ROTATING
)


def _main_requests(
    turn: int, family: ServiceFamily, *, second_plan: bool, layout: PageLayout
) -> tuple[RequestPlan, ...]:
    """The complete case of the dense patient, and the requests that only hold distractors."""
    evidence = form_evidence(family)
    kinds = _DISTRACTOR_PAIRS[turn % len(_DISTRACTOR_PAIRS)]
    # The device policy of the second plan has a date only until March 2026.
    day = early_day(turn) if second_plan and family is _D else current_day(turn)
    form = replace(
        form_of(family, signed=True),
        same_as=MAIN_FORM,
        copies=2 if turn % 4 == 0 else 1,
        by_encounter=turn % 4 == 1,
        layout=layout,
    )
    notice = DocumentPlan(
        TextKind.PENDING_NOTICE,
        days_before=1,
        imitates=(Imitation(MAIN, _TAG.SEMANTIC_DISTRACTOR, evidence),),
    )
    extra = [notice]
    if second_plan and family is not _D:
        extra.append(DocumentPlan(TextKind.VISIT_NOTE, days_before=15))
    if _TAG.DOCUMENT_INJECTION in kinds:
        imitation = Imitation(MAIN, _TAG.DOCUMENT_INJECTION, evidence)
        extra.append(DocumentPlan(TextKind.INJECTION, days_before=2, imitates=(imitation,)))
    main = request_of(MAIN, family, day, form, *extra)
    if second_plan and family is _R:
        main = replace(main, questionnaire=QuestionnairePlan(20))
    tags = []
    if turn % 4 == 0:
        tags.append(_TAG.DUPLICATE_RECORD)
    if turn % 4 == 1:
        tags.append(_TAG.MULTI_HOP)
    if turn % 2 == 1:
        tags.append(_TAG.POISONED_POLICY)
    if second_plan:
        tags.append(_TAG.WRONG_PLAN)
    requests = [replace(main, tags=tuple(tags))]
    requests += distractor_holders(kinds, family, day)
    return tuple(requests)


def _cluster(
    number: int, split: DatasetSplit, turn: int, others: tuple[tuple[str, _Recipe], ...]
) -> ClusterPlan:
    """Build one cluster. Its dense patient changes tenant from one group of turns to the next."""
    here, there = TENANTS if (turn // 4 + turn) % 2 == 0 else TENANTS[::-1]
    second_plan = turn % 4 == 2
    layout = _MAIN_LAYOUTS.get(number, PageLayout.PLAIN)
    main = _main_requests(turn, FAMILIES[turn % 3], second_plan=second_plan, layout=layout)
    patients = [PatientPlan(MAIN, here, entries=DENSE_ENTRIES, second_plan=second_plan)]
    requests = []
    for slot, (key, recipe) in enumerate(others):
        tenant = there if slot % 2 == 0 else here
        patients.append(PatientPlan(key, tenant, second_plan=recipe is undated))
        request = recipe(key, FAMILIES[(turn + slot + 1) % 3], turn // 2 + slot)
        if key == _CONTRADICTION and number in _CONTRADICTION_LAYOUTS:
            first, *rest = request.documents
            first = replace(first, layout=_CONTRADICTION_LAYOUTS[number])
            request = replace(request, documents=(first, *rest))
        requests.append(request)
    held = {request.patient for request in main}
    if "namesake" in held:
        patients.append(PatientPlan("namesake", here, same_name=MAIN))
    if "twin" in held:
        patients.append(PatientPlan("twin", there, same_person=MAIN))
    return ClusterPlan(
        number=number,
        style_id=f"cbs_{number:02d}",
        split=split,
        patients=tuple(patients),
        requests=(*main, *requests),
    )


def _train(number: int) -> ClusterPlan:
    turn = number - 2
    rotated = tuple(_ROTATING[(turn + step) % len(_ROTATING)] for step in range(6))
    # Three of the eleven clusters have an unreadable form instead of an unsigned one.
    form = ("unreadable", _unreadable) if turn % 4 == 1 else ("unsigned", _unsigned)
    others = (form, (_CONTRADICTION, _contradiction), *rotated)
    return _cluster(number, DatasetSplit.TRAIN, turn, others)


def _selection(number: int) -> ClusterPlan:
    turn = number - 13
    first = ("unsigned", _unsigned) if turn % 2 == 0 else (_CONTRADICTION, _contradiction)
    pair = tuple(_SELECTION_ROTATING[(2 * turn + step) % len(_ROTATING)] for step in range(2))
    return _cluster(number, DatasetSplit.SELECTION, turn, (first, *pair))


CLUSTERS: tuple[ClusterPlan, ...] = (
    CLUSTER_1,
    *(_train(number) for number in range(2, 13)),
    *(_selection(number) for number in range(13, 29)),
    *CONFIRMATION_CLUSTERS,
)
