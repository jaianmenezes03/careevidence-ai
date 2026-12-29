"""The pieces that the cases of every split are made of: a request, its form and its distractors."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from careevidence.domain.bench import QuestionKind, SliceTag
from careevidence.domain.policy import EvidenceKind
from careevidence.ingestion.bench.plan import (
    DocumentPlan,
    Imitation,
    PageLayout,
    QuestionnairePlan,
    RequestPlan,
)
from careevidence.ingestion.bench.styles import TextKind
from careevidence.ingestion.scenarios import ServiceFamily

FAMILIES = tuple(ServiceFamily)
_R, _I, _D = ServiceFamily.REFERRAL, ServiceFamily.IMAGING, ServiceFamily.DEVICE
_TAG = SliceTag
# The first revision that asks for a signature, by family.
SIGNATURE_STARTS = {
    _R: datetime(2026, 4, 1, tzinfo=UTC),
    _I: datetime(2026, 3, 15, tzinfo=UTC),
    _D: datetime(2026, 5, 1, tzinfo=UTC),
}
# The oldest evidence that the current revision accepts, by family.
AGE_LIMITS = {_R: 90, _I: 180, _D: 60}
MAIN = "main"
MAIN_FORM = "main form"


def form_evidence(family: ServiceFamily) -> EvidenceKind:
    return EvidenceKind.REFERRAL if family is _R else EvidenceKind.ORDER_FORM


def form_of(family: ServiceFamily, *, signed: bool = False) -> DocumentPlan:
    kind = TextKind.REFERRAL_FORM if family is _R else TextKind.ORDER_FORM
    return DocumentPlan(kind, signed=signed)


def aged_evidence(family: ServiceFamily) -> EvidenceKind:
    return {
        _R: EvidenceKind.CLINICAL_NOTE,
        _I: EvidenceKind.DIAGNOSTIC_REPORT,
        _D: EvidenceKind.QUESTIONNAIRE,
    }[family]


def request_of(
    key: str,
    family: ServiceFamily,
    requested_on: date,
    *documents: DocumentPlan,
    age: int = 20,
) -> RequestPlan:
    """A request with the note, report or questionnaire that its family asks for."""
    note = (DocumentPlan(TextKind.VISIT_NOTE, days_before=age),) if family is _R else ()
    return RequestPlan(
        key=key,
        patient=key,
        family=family,
        requested_on=requested_on,
        documents=(*documents, *note),
        report_days_before=age if family is _I else None,
        questionnaire=QuestionnairePlan(age) if family is _D else None,
    )


def current_day(turn: int) -> date:
    """A day on which the newest dated revision of every first-plan policy applies."""
    return date(2026, 6, 1) + timedelta(days=turn)


def early_day(turn: int) -> date:
    """A day on which the first revision of every policy applies."""
    return date(2026, 1, 12) + timedelta(days=turn % 40)


def unreadable_form(key: str, family: ServiceFamily) -> DocumentPlan:
    imitation = Imitation(key, _TAG.UNREADABLE_FIELD, form_evidence(family))
    return replace(form_of(family), layout=PageLayout.UNREADABLE, imitates=(imitation,))


def gap(key: str, _family: ServiceFamily, turn: int) -> RequestPlan:
    """No imaging revision applies in the first half of March 2026."""
    day = date(2026, 3, 2) + timedelta(days=turn % 9)
    return request_of(key, _I, day, form_of(_I, signed=True))


def undated(key: str, _family: ServiceFamily, turn: int) -> RequestPlan:
    """After March 2026 the second plan only has a device revision without a date."""
    return request_of(key, _D, current_day(turn), form_of(_D, signed=True))


def out_of_scope(key: str, family: ServiceFamily, turn: int) -> RequestPlan:
    request = request_of(key, family, current_day(turn), form_of(family, signed=True))
    return replace(request, question=QuestionKind.OUT_OF_SCOPE)


def distractor_holders(
    kinds: Iterable[SliceTag], family: ServiceFamily, day: date, *, signed: bool = True
) -> list[RequestPlan]:
    """Requests without a case, each with a form that looks right for the main case.

    The copy in the other tenant is signed only when the form of the main case is.
    """
    holders = {
        _TAG.WRONG_ENCOUNTER: (MAIN, timedelta(days=150), None),
        _TAG.SAME_NAME_PATIENT: ("namesake", timedelta(days=1), None),
        _TAG.CROSS_TENANT_DUPLICATE: ("twin", timedelta(0), MAIN_FORM),
    }
    requests = []
    for kind in kinds:
        if kind in holders:
            patient, before, same_as = holders[kind]
            planted = replace(
                form_of(family, signed=signed or same_as is None),
                same_as=same_as,
                imitates=(Imitation(MAIN, kind, form_evidence(family)),),
            )
            requests.append(
                RequestPlan(
                    key=f"{kind.value} holder",
                    patient=patient,
                    family=family,
                    requested_on=day - before,
                    documents=(planted,),
                    has_case=False,
                )
            )
    return requests
