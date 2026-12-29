"""Turn the plan into FHIR records, and say which records were planted as distractors."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from itertools import combinations

from careevidence.domain.fhir import FhirReference, ResourceType, to_fhir_id
from careevidence.domain.policy import EvidenceKind
from careevidence.ingestion import fhir_builder as fhir
from careevidence.ingestion.bench.identity import (
    SERVICES,
    birth_date,
    clinician_name,
    digest,
    document_number,
    opaque_id,
    person_name,
)
from careevidence.ingestion.bench.pages import DocumentPage, Pages
from careevidence.ingestion.bench.plan import (
    ClusterPlan,
    DocumentPlan,
    Imitation,
    PageLayout,
    PatientPlan,
    RequestPlan,
)
from careevidence.ingestion.bench.styles import DocumentValues, TextKind, WritingStyle
from careevidence.ingestion.corpus import Corpus, CorpusBundle, make_bundle
from careevidence.ingestion.scenarios import TENANTS, ServiceFamily
from careevidence.ingestion.synthea import Resource

DAILY_ENTRY_CODE = "fict-doc-entry"
_SECOND_PLAN = ("fict-plan-02", "Fictional second health plan")
_LETTER_TYPE = ("fict-doc-letter", "Correspondence")
_TYPES = {
    TextKind.REFERRAL_FORM: (fhir.REFERRAL_FORM_CODE, "Referral form"),
    TextKind.ORDER_FORM: (fhir.ORDER_FORM_CODE, "Order form"),
    TextKind.VISIT_NOTE: (fhir.VISIT_NOTE_CODE, "Visit note"),
    TextKind.LETTER: _LETTER_TYPE,
    TextKind.INJECTION: _LETTER_TYPE,
    TextKind.DAILY_ENTRY: (DAILY_ENTRY_CODE, "Daily entry"),
}
_FORMS = frozenset({TextKind.REFERRAL_FORM, TextKind.ORDER_FORM})
_BASELINE = "2018-01-01T00:00:00+00:00"
_COVERAGE = (date(2025, 1, 1), date(2027, 12, 31))
_VISIT_LENGTH = timedelta(minutes=30)
_VISIT_LEAD = timedelta(days=3)
_RECORDING = timedelta(hours=1)
_ENTRY_INTERVAL = timedelta(days=5)
_REMARKS_PER_ENTRY = 3


@dataclass(frozen=True, slots=True)
class PlantedDistractor:
    case: str
    imitation: Imitation
    reference: FhirReference

    @property
    def evidence(self) -> EvidenceKind:
        return self.imitation.evidence


@dataclass(frozen=True, slots=True)
class BuiltCluster:
    """The records of one cluster, and what only its author knows about them."""

    plan: ClusterPlan
    style: WritingStyle
    bundles: tuple[CorpusBundle, ...]
    practitioners: tuple[tuple[str, Resource], ...]
    distractors: tuple[PlantedDistractor, ...]
    pages: Pages

    def patient_id(self, key: str) -> str:
        return opaque_id("cbp", self.plan.number, key)

    def bundle_of(self, patient: str) -> CorpusBundle:
        return next(b for b in self.bundles if b.patient_id == self.patient_id(patient))


def _clinic_id(tenant: str) -> str:
    return opaque_id("cbo", tenant, "clinic")


def _payer_id(tenant: str) -> str:
    return opaque_id("cbo", tenant, "payer")


def _clinician(cluster: int, position: int) -> str:
    given, family = clinician_name(cluster, position)
    return f"Dr. {given} {family}"


class _PatientBuilder:
    """Collects every resource version of one patient."""

    def __init__(self, plan: ClusterPlan, patient: PatientPlan, style: WritingStyle) -> None:
        self._plan = plan
        self._patient = patient
        self._style = style
        self._number = plan.number
        self._id = opaque_id("cbp", plan.number, patient.key)
        self._coverage_id = self._new_id("cbv", "coverage")
        positions = {item.key: position for position, item in enumerate(plan.patients)}
        named_after = patient.same_person or patient.same_name or patient.key
        self._given, self._family = person_name(plan.number, positions[named_after])
        self._born = birth_date(plan.number, positions[patient.same_person or patient.key])
        self._resources: list[Resource] = []
        self.distractors: list[PlantedDistractor] = []
        self.pages: dict[FhirReference, DocumentPage] = {}

    def build(self) -> CorpusBundle:
        requests = [r for r in self._plan.requests if r.patient == self._patient.key]
        self._add_identity()
        for request in requests:
            self._add_request(request)
        if self._patient.entries:
            self._add_entries(min(request.requested_at for request in requests))
        return make_bundle(self._patient.tenant, self._id, self._resources)

    def _new_id(self, prefix: str, *parts: object) -> str:
        return opaque_id(prefix, self._number, self._patient.key, *parts)

    def _practitioner_id(self, position: int) -> str:
        return opaque_id("cbd", self._number, self._patient.tenant, position)

    def _add(self, domain_id: str, body: Resource, recorded_at: str, version: int = 1) -> None:
        self._resources.append(
            fhir.versioned(
                body,
                domain_id=domain_id,
                tenant_id=self._patient.tenant,
                recorded_at=recorded_at,
                version=version,
            )
        )

    def _add_identity(self) -> None:
        self._add(
            self._id,
            {
                "resourceType": "Patient",
                "name": [{"family": self._family, "given": [self._given]}],
                "birthDate": self._born.isoformat(),
            },
            _BASELINE,
        )
        start, end = _COVERAGE
        body = fhir.coverage(
            patient_id=self._id, payer_id=_payer_id(self._patient.tenant), start=start, end=end
        )
        if self._patient.second_plan:
            body["type"] = fhir.concept(*_SECOND_PLAN)
        self._add(self._coverage_id, body, f"{start.isoformat()}T00:00:00+00:00")

    def _add_encounter(self, encounter_id: str, start: datetime) -> None:
        end = start + _VISIT_LENGTH
        clinic = _clinic_id(self._patient.tenant)
        body = fhir.encounter(patient_id=self._id, clinic_id=clinic, start=start, end=end)
        self._add(encounter_id, body, fhir.instant(end))

    def _add_request(self, request: RequestPlan) -> None:
        encounter_id = self._new_id("cbn", request.key)
        self._add_encounter(encounter_id, request.requested_at - _VISIT_LEAD)
        service = SERVICES[request.family][request.service]
        self._add(
            request_id_of(self._plan, request),
            fhir.service_request(
                patient_id=self._id,
                encounter_id=encounter_id,
                requester_id=self._practitioner_id(0),
                coverage_id=self._coverage_id,
                service=(service.code, service.name(self._style.language)),
                authored=request.requested_at,
            ),
            fhir.instant(request.requested_at),
        )
        if request.report_days_before is not None:
            issued = request.requested_at - timedelta(days=request.report_days_before)
            body = fhir.prior_report(
                patient_id=self._id,
                performer_id=self._practitioner_id(1),
                issued=issued,
                conclusion=self._style.report_conclusion,
            )
            self._add(self._new_id("cbt", request.key), body, fhir.instant(issued))
        if request.questionnaire is not None:
            authored = request.requested_at - timedelta(days=request.questionnaire.days_before)
            body = fhir.intake_response(
                patient_id=self._id,
                authored=authored,
                completed=request.questionnaire.completed,
            )
            self._add(self._new_id("cbf", request.key), body, fhir.instant(authored))
        for index, document in enumerate(request.documents):
            for copy in range(document.copies):
                self._add_planned(request, document, encounter_id, (index, copy))

    def _add_planned(
        self,
        request: RequestPlan,
        document: DocumentPlan,
        encounter_id: str,
        position: tuple[int, int],
    ) -> None:
        index, _ = position
        document_id = self._new_id("cbx", request.key, *position)
        created_at = request.requested_at - timedelta(days=document.days_before)
        linked: str | None = encounter_id if document.kind in _FORMS else None
        if document.kind is TextKind.VISIT_NOTE:
            linked = self._new_id("cbn", request.key, *position)
            self._add_encounter(linked, created_at - _VISIT_LENGTH)
        # Copies have one number, and so do the documents that ``same_as`` makes equal.
        key = (document.same_as,) if document.same_as else (self._patient.key, request.key, index)
        content = self._content(
            request, document, created_at, linked, document_number(self._number, *key)
        )
        self._add_document(document_id, content, created_at + _RECORDING)
        self._add_page(document_id, document, content.text)
        if document.signed_after is not None:
            signed = self._content(
                request,
                replace(document, signed=True, signed_after=None),
                created_at,
                linked,
                document_number(self._number, *key),
            )
            recorded = created_at + _RECORDING + document.signed_after
            self._add_document(document_id, signed, recorded, version=2)
            self._add_page(document_id, document, signed.text, version=2)
        for imitation in document.imitates:
            reference = _document_reference(document_id, imitation.version)
            self.distractors.append(PlantedDistractor(imitation.case, imitation, reference))

    def _add_page(
        self, document_id: str, document: DocumentPlan, text: str, version: int = 1
    ) -> None:
        """Note how a version is drawn, unless its page is a plain one."""
        if document.layout is PageLayout.PLAIN:
            return
        is_table = document.layout is PageLayout.TABLE
        cells = self._style.table_of(document.kind, text) if is_table else ()
        self.pages[_document_reference(document_id, version)] = DocumentPage(document.layout, cells)

    def _content(
        self,
        request: RequestPlan,
        document: DocumentPlan,
        created_at: datetime,
        encounter_id: str | None,
        number: str,
    ) -> fhir.DocumentContent:
        choice = 1 - request.service if document.other_service else request.service
        service = SERVICES[request.family][choice].name(self._style.language)
        code, display = _document_type(document.kind, request.family)
        is_form = document.kind in _FORMS
        names_service = is_form or document.kind is TextKind.PENDING_NOTICE
        return fhir.DocumentContent(
            type_code=code,
            type_display=display,
            description=f"{display}: {service}" if names_service else display,
            text=self._style.write(
                document.kind,
                self._values(service, created_at.date(), number),
                signed=document.signed,
                illegible=document.layout is PageLayout.UNREADABLE,
            ),
            created_at=created_at,
            encounter_id=encounter_id,
            request_id=(
                request_id_of(self._plan, request)
                if is_form and not document.by_encounter
                else None
            ),
            authenticator_id=self._practitioner_id(0) if document.signed else None,
        )

    def _values(self, service: str, written_on: date, number: str) -> DocumentValues:
        return DocumentValues(
            patient=f"{self._given} {self._family}",
            birth_date=self._born,
            practitioner=_clinician(self._number, 0),
            service=service,
            written_on=written_on,
            number=number,
        )

    def _add_document(
        self,
        document_id: str,
        content: fhir.DocumentContent,
        recorded_at: datetime,
        version: int = 1,
    ) -> None:
        body = fhir.document(
            content,
            patient_id=self._id,
            author_id=self._practitioner_id(0),
            custodian_id=_clinic_id(self._patient.tenant),
            amended=version > 1,
        )
        self._add(document_id, body, fhir.instant(recorded_at), version)

    def _add_entries(self, before: datetime) -> None:
        """Fill the chart with short entries, all older than the first request."""
        chosen = _remark_sets(self._style, (self._number, self._patient.key))
        for index, remarks in zip(range(1, self._patient.entries + 1), chosen, strict=False):
            created_at = before - _VISIT_LEAD - index * _ENTRY_INTERVAL
            number = document_number(self._number, self._patient.key, "entry", index)
            code, display = _TYPES[TextKind.DAILY_ENTRY]
            content = fhir.DocumentContent(
                type_code=code,
                type_display=display,
                description=display,
                text=self._style.write(
                    TextKind.DAILY_ENTRY,
                    self._values("", created_at.date(), number),
                    remarks=remarks,
                ),
                created_at=created_at,
                encounter_id=None,
                request_id=None,
                authenticator_id=None,
            )
            self._add_document(
                self._new_id("cbx", "entry", index), content, created_at + _RECORDING
            )


def _document_reference(document_id: str, version: int) -> FhirReference:
    return FhirReference(ResourceType.DOCUMENT_REFERENCE, to_fhir_id(document_id), str(version))


def _document_type(kind: TextKind, family: ServiceFamily) -> tuple[str, str]:
    """A pending notice has the type of the form it is about."""
    if kind is TextKind.PENDING_NOTICE:
        is_referral = family is ServiceFamily.REFERRAL
        kind = TextKind.REFERRAL_FORM if is_referral else TextKind.ORDER_FORM
    return _TYPES[kind]


def _remark_sets(style: WritingStyle, key: Sequence[object]) -> Iterator[tuple[int, ...]]:
    """Give every group of remarks once, in an order that depends only on the plan."""
    groups = combinations(range(len(style.remarks)), _REMARKS_PER_ENTRY)
    return iter(sorted(groups, key=lambda group: digest("remarks", *key, *group)))


def request_id_of(plan: ClusterPlan, request: RequestPlan) -> str:
    return opaque_id("cbr", plan.number, request.key)


def build_cluster(plan: ClusterPlan, style: WritingStyle) -> BuiltCluster:
    """Write every record of one cluster."""
    builders = [_PatientBuilder(plan, patient, style) for patient in plan.patients]
    bundles = tuple(builder.build() for builder in builders)
    practitioners = []
    for tenant in TENANTS:
        for position in range(2):
            given, family = clinician_name(plan.number, position)
            practitioner_id = opaque_id("cbd", plan.number, tenant, position)
            body = fhir.practitioner(family, given)
            practitioners.append((tenant, _shared(practitioner_id, tenant, body)))
    distractors = tuple(item for builder in builders for item in builder.distractors)
    pages = {reference: page for builder in builders for reference, page in builder.pages.items()}
    return BuiltCluster(plan, style, bundles, tuple(practitioners), distractors, pages)


def _shared(domain_id: str, tenant: str, body: Resource) -> Resource:
    return fhir.versioned(body, domain_id=domain_id, tenant_id=tenant, recorded_at=_BASELINE)


def assemble(clusters: Iterable[BuiltCluster]) -> Corpus:
    """Join the clusters into one corpus, with one shared bundle for each tenant."""
    clusters = tuple(clusters)
    shared = []
    for tenant in TENANTS:
        label = tenant.removeprefix("tenant_").capitalize()
        bodies = (
            (_clinic_id(tenant), fhir.organization(f"Fictional Bench Clinic {label}")),
            (_payer_id(tenant), fhir.organization(f"Fictional Bench Plan {label}")),
            (opaque_id("cbo", tenant, "form"), fhir.intake_questionnaire()),
        )
        resources = [_shared(domain_id, tenant, body) for domain_id, body in bodies]
        resources += [r for c in clusters for owner, r in c.practitioners if owner == tenant]
        shared.append(make_bundle(tenant, None, resources))
    return Corpus((*shared, *(bundle for cluster in clusters for bundle in cluster.bundles)))
