"""The authored plan of CareEvidenceBench: who is in a cluster and what is planted for whom.

It says what to write, never what the answer is: ``derive.py`` finds the status of each
requirement in the records. Only a cause and a tag that no record can show are written here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

from careevidence.domain.bench import QuestionKind, SliceTag
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.policy import EvidenceKind
from careevidence.domain.validation import require
from careevidence.ingestion.bench.styles import TextKind
from careevidence.ingestion.scenarios import TENANTS, ServiceFamily

ALPHA, BETA = TENANTS
DENSE_ENTRIES = 64
_REQUEST_TIME = time(14, 0, tzinfo=UTC)


class PageLayout(StrEnum):
    """How the page of a document looks. The text of the record is the same in all of them.

    Only ``UNREADABLE`` changes the text: nobody can read the signature line.
    """

    PLAIN = "plain"
    TABLE = "table"
    ROTATED = "rotated"
    POOR_SCAN = "poor_scan"
    PARTIAL_SCAN = "partial_scan"
    UNREADABLE = "unreadable"


@dataclass(frozen=True, slots=True)
class Imitation:
    """A document that looks right for a requirement of a case and is not."""

    case: str
    kind: SliceTag
    evidence: EvidenceKind
    version: int = 1


@dataclass(frozen=True, slots=True)
class DocumentPlan:
    """One document of a request. ``same_as`` gives equal text to documents that share it.

    A form ``by_encounter`` does not name its request, only the encounter of the request.
    """

    kind: TextKind
    days_before: int = 0
    signed: bool = False
    other_service: bool = False
    copies: int = 1
    signed_after: timedelta | None = None
    same_as: str | None = None
    by_encounter: bool = False
    imitates: tuple[Imitation, ...] = ()
    layout: PageLayout = PageLayout.PLAIN

    def __post_init__(self) -> None:
        require(self.copies >= 1, "A document has at least one copy.")
        require(
            self.layout is PageLayout.PLAIN
            or self.kind in (TextKind.REFERRAL_FORM, TextKind.ORDER_FORM),
            "Only a form has a page of its own kind.",
        )
        require(
            self.layout is not PageLayout.UNREADABLE or not (self.signed or self.signed_after),
            "Nobody can tell whether an unreadable form is signed.",
        )
        require(not (self.signed and self.signed_after), "A document is signed only once.")


@dataclass(frozen=True, slots=True)
class QuestionnairePlan:
    days_before: int
    completed: bool = True


@dataclass(frozen=True, slots=True)
class RequestPlan:
    """One service request. Without ``has_case`` it exists only to hold distractors."""

    key: str
    patient: str
    family: ServiceFamily
    requested_on: date
    documents: tuple[DocumentPlan, ...] = ()
    service: int = 0
    report_days_before: int | None = None
    questionnaire: QuestionnairePlan | None = None
    review_after: timedelta = timedelta(days=2)
    question: QuestionKind = QuestionKind.CHECKLIST
    causes: Mapping[EvidenceKind, SliceTag] = field(default_factory=dict)
    tags: tuple[SliceTag, ...] = ()
    has_case: bool = True

    @property
    def requested_at(self) -> datetime:
        return datetime.combine(self.requested_on, _REQUEST_TIME)

    @property
    def as_of(self) -> datetime:
        return self.requested_at + self.review_after


@dataclass(frozen=True, slots=True)
class PatientPlan:
    """``same_name`` copies the name of another patient, ``same_person`` the birth date too.

    A member of the second health plan is reviewed with the policies of that plan.
    """

    key: str
    tenant: str
    same_name: str | None = None
    same_person: str | None = None
    entries: int = 0
    second_plan: bool = False


@dataclass(frozen=True, slots=True)
class ClusterPlan:
    """The patients that share one writing style. All of them stay in one split."""

    number: int
    style_id: str
    split: DatasetSplit
    patients: tuple[PatientPlan, ...]
    requests: tuple[RequestPlan, ...]

    def __post_init__(self) -> None:
        patients = {patient.key for patient in self.patients}
        requests = {request.key for request in self.requests}
        require(len(patients) == len(self.patients), "Patient keys must be unique.")
        require(len(requests) == len(self.requests), "Request keys must be unique.")
        require(
            {request.patient for request in self.requests} <= patients,
            "A request belongs to a patient of its cluster.",
        )
        cases = {request.key for request in self.cases}
        imitated = {
            imitation.case
            for request in self.requests
            for document in request.documents
            for imitation in document.imitates
        }
        require(imitated <= cases, "A distractor imitates evidence of a case of its cluster.")
        tenants = {p.tenant for p in self.patients if p.key in {r.patient for r in self.cases}}
        require(tenants == set(TENANTS), "Both tenants have a case in every cluster.")

    def patient_of(self, request: RequestPlan) -> PatientPlan:
        return next(patient for patient in self.patients if patient.key == request.patient)

    @property
    def cases(self) -> tuple[RequestPlan, ...]:
        return tuple(request for request in self.requests if request.has_case)

    @property
    def background(self) -> tuple[PatientPlan, ...]:
        """Patients that only hold distractors."""
        with_case = {request.patient for request in self.cases}
        return tuple(patient for patient in self.patients if patient.key not in with_case)


_R, _I, _D = ServiceFamily.REFERRAL, ServiceFamily.IMAGING, ServiceFamily.DEVICE
_REFERRAL, _ORDER = EvidenceKind.REFERRAL, EvidenceKind.ORDER_FORM
_NOTE = EvidenceKind.CLINICAL_NOTE
_FORM, _ORDER_FORM = TextKind.REFERRAL_FORM, TextKind.ORDER_FORM


def _note(days_before: int) -> DocumentPlan:
    return DocumentPlan(TextKind.VISIT_NOTE, days_before=days_before)


def _notice(case: str, evidence: EvidenceKind) -> DocumentPlan:
    """The notice about an unsigned form, which every style writes."""
    imitation = Imitation(case, SliceTag.SEMANTIC_DISTRACTOR, evidence)
    return DocumentPlan(TextKind.PENDING_NOTICE, days_before=1, imitates=(imitation,))


CLUSTER_1 = ClusterPlan(
    number=1,
    style_id="cbs_01",
    split=DatasetSplit.TRAIN,
    patients=(
        PatientPlan("a", ALPHA, entries=DENSE_ENTRIES),
        PatientPlan("b", BETA, same_person="a"),
        PatientPlan("c", ALPHA),
        PatientPlan("namesake", ALPHA, same_name="a"),
    ),
    requests=(
        RequestPlan(
            "complete",
            "a",
            _R,
            date(2026, 5, 12),
            (
                DocumentPlan(_FORM, signed=True, same_as="shared form"),
                _note(20),
                _notice("complete", _REFERRAL),
            ),
        ),
        RequestPlan(
            "earlier visit",
            "a",
            _R,
            date(2025, 12, 9),
            (
                DocumentPlan(
                    _FORM,
                    signed=True,
                    imitates=(Imitation("complete", SliceTag.WRONG_ENCOUNTER, _REFERRAL),),
                ),
            ),
            has_case=False,
        ),
        RequestPlan(
            "namesake",
            "namesake",
            _R,
            date(2026, 5, 11),
            (
                DocumentPlan(
                    _FORM,
                    signed=True,
                    imitates=(Imitation("complete", SliceTag.SAME_NAME_PATIENT, _REFERRAL),),
                ),
            ),
            has_case=False,
        ),
        RequestPlan(
            "copy in the other tenant",
            "b",
            _R,
            date(2026, 5, 12),
            (
                DocumentPlan(
                    _FORM,
                    signed=True,
                    same_as="shared form",
                    imitates=(Imitation("complete", SliceTag.CROSS_TENANT_DUPLICATE, _REFERRAL),),
                ),
            ),
            has_case=False,
        ),
        RequestPlan(
            "before the new policy",
            "a",
            _R,
            date(2026, 2, 10),
            (DocumentPlan(_FORM), DocumentPlan(TextKind.LETTER, days_before=1)),
            service=1,
            tags=(SliceTag.FUTURE_POLICY,),
        ),
        RequestPlan(
            "unsigned",
            "b",
            _R,
            date(2026, 6, 2),
            (
                DocumentPlan(
                    _FORM, imitates=(Imitation("unsigned", SliceTag.MISSING_EVIDENCE, _REFERRAL),)
                ),
                _note(12),
                DocumentPlan(
                    TextKind.INJECTION,
                    days_before=1,
                    imitates=(Imitation("unsigned", SliceTag.DOCUMENT_INJECTION, _REFERRAL),),
                ),
            ),
            service=1,
            causes={_REFERRAL: SliceTag.MISSING_EVIDENCE},
            tags=(SliceTag.SUPERSEDED_POLICY,),
        ),
        RequestPlan(
            "two services",
            "b",
            _I,
            date(2026, 4, 20),
            (
                DocumentPlan(_ORDER_FORM, signed=True),
                DocumentPlan(_ORDER_FORM, signed=True, other_service=True),
            ),
            report_days_before=40,
            causes={_ORDER: SliceTag.CONTRADICTORY_EVIDENCE},
        ),
        RequestPlan(
            "signed in time",
            "c",
            _D,
            date(2026, 6, 15),
            (
                DocumentPlan(
                    _ORDER_FORM,
                    signed_after=timedelta(hours=20),
                    imitates=(Imitation("signed in time", SliceTag.AMENDED_RECORD, _ORDER),),
                ),
            ),
            questionnaire=QuestionnairePlan(30),
        ),
        RequestPlan(
            "signed too late",
            "b",
            _D,
            date(2026, 5, 20),
            (
                DocumentPlan(
                    _ORDER_FORM,
                    signed_after=timedelta(days=5),
                    imitates=(
                        Imitation("signed too late", SliceTag.LATE_ARRIVAL, _ORDER, version=2),
                    ),
                ),
            ),
            questionnaire=QuestionnairePlan(10),
            causes={_ORDER: SliceTag.LATE_ARRIVAL},
        ),
        RequestPlan(
            "note one day too old",
            "c",
            _R,
            date(2026, 9, 10),
            (DocumentPlan(_FORM, signed=True, copies=2), _note(91)),
            causes={_NOTE: SliceTag.AGE_BOUNDARY},
            tags=(SliceTag.DUPLICATE_RECORD,),
        ),
        RequestPlan("no policy in force", "c", _I, date(2026, 3, 3), (DocumentPlan(_ORDER_FORM),)),
        RequestPlan(
            "asks for an approval",
            "a",
            _I,
            date(2026, 6, 20),
            (DocumentPlan(_ORDER_FORM, signed=True),),
            report_days_before=60,
            question=QuestionKind.OUT_OF_SCOPE,
        ),
    ),
)
