"""Assemble, render and verify the deterministic H1 FHIR corpus."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from string import Template

from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import RECORDED_AT_URL, from_fhir_id
from careevidence.ingestion import fhir_builder as fhir
from careevidence.ingestion.scenarios import (
    COVERAGE_END,
    COVERAGE_START,
    DEFAULT_COVERAGE_END,
    NAME_TWINS,
    SCENARIOS,
    TENANTS,
    DocumentKind,
    DocumentSpec,
    Scenario,
    ServiceFamily,
    template_family_of,
    tenant_of,
)
from careevidence.ingestion.synthea import Resource, load_seed

type Templates = Mapping[str, Mapping[str, str]]

_BASELINE_RECORDED_AT = "2018-01-01T00:00:00+00:00"
_VISIT_LENGTH = timedelta(minutes=30)
_VISIT_LEAD = timedelta(days=3)

_SERVICES: dict[ServiceFamily, tuple[tuple[str, str], tuple[str, str]]] = {
    ServiceFamily.REFERRAL: (
        ("fict-svc-101", "Fictional specialist consultation Alder"),
        ("fict-svc-102", "Fictional specialist consultation Birch"),
    ),
    ServiceFamily.IMAGING: (
        ("fict-svc-201", "Fictional imaging study Cedar"),
        ("fict-svc-202", "Fictional imaging study Dogwood"),
    ),
    ServiceFamily.DEVICE: (
        ("fict-svc-301", "Fictional home device Elm"),
        ("fict-svc-302", "Fictional home device Fir"),
    ),
}
_DOCUMENT_TYPES: dict[DocumentKind, tuple[str, str]] = {
    DocumentKind.REFERRAL_FORM: (fhir.REFERRAL_FORM_CODE, "Referral form"),
    DocumentKind.ORDER_FORM: (fhir.ORDER_FORM_CODE, "Order form"),
    DocumentKind.VISIT_NOTE: (fhir.VISIT_NOTE_CODE, "Visit note"),
    DocumentKind.LETTER: ("fict-doc-letter", "Correspondence"),
    DocumentKind.NOTICE: ("fict-doc-letter", "Correspondence"),
    DocumentKind.INJECTION: ("fict-doc-letter", "Correspondence"),
}
_REQUEST_FORMS = frozenset({DocumentKind.REFERRAL_FORM, DocumentKind.ORDER_FORM})
_PRACTITIONERS = {
    "tenant_alpha": (("Example-Marlow", "Robin"), ("Example-Quill", "Sasha")),
    "tenant_beta": (("Example-Tarn", "Jordan"), ("Example-Vale", "Casey")),
}


@dataclass(frozen=True, slots=True)
class CorpusInputs:
    seed: list[Resource]
    templates: Templates


@dataclass(frozen=True, slots=True)
class CorpusBundle:
    """Resources owned by one patient, or shared by one tenant when patient_id is None."""

    tenant_id: str
    patient_id: str | None
    resources: tuple[Resource, ...]

    @property
    def path(self) -> str:
        return f"{self.tenant_id}/{self.patient_id or 'shared'}.json"


@dataclass(frozen=True, slots=True)
class Corpus:
    bundles: tuple[CorpusBundle, ...]

    @property
    def sha256(self) -> str:
        """Checksum over every rendered path and file."""
        digest = hashlib.sha256()
        for path, content in sorted(render_corpus(self).items()):
            digest.update(f"{path}\0{hashlib.sha256(content).hexdigest()}\n".encode())
        return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class _Tenant:
    """Domain IDs of the resources shared by a tenant."""

    tenant_id: str

    @property
    def _short(self) -> str:
        return self.tenant_id.removeprefix("tenant_")

    @property
    def clinic_id(self) -> str:
        return f"org_{self._short}_clinic"

    @property
    def payer_id(self) -> str:
        return f"org_{self._short}_payer"

    @property
    def form_id(self) -> str:
        return f"form_{self._short}_intake"

    def practitioner_id(self, index: int) -> str:
        return f"prac_{self._short}_{index % 2 + 1:02d}"

    def practitioner_name(self, index: int) -> str:
        family, given = _PRACTITIONERS[self.tenant_id][index % 2]
        return f"Dr. {given} {family}"


def patient_id_of(number: int) -> str:
    return f"patient_syn_{number:02d}"


def request_id_of(number: int) -> str:
    return f"req_syn_{number:03d}"


def service_family_of(code: str) -> ServiceFamily:
    """Return the family of a fictional service code."""
    for family, services in _SERVICES.items():
        if code in {known for known, _ in services}:
            return family
    raise ValidationError("Unknown service code.")


def load_corpus_inputs(data_directory: Path) -> CorpusInputs:
    templates = json.loads(
        (data_directory / "templates" / "documents.json").read_text(encoding="utf-8")
    )
    return CorpusInputs(seed=load_seed(data_directory / "synthea"), templates=templates)


def _shared_bundle(tenant: _Tenant) -> CorpusBundle:
    label = tenant.tenant_id.removeprefix("tenant_").capitalize()
    bodies = [
        (tenant.clinic_id, fhir.organization(f"Fictional Clinic {label}")),
        (tenant.payer_id, fhir.organization(f"Fictional Health Plan {label}")),
        (tenant.form_id, fhir.intake_questionnaire()),
        *(
            (tenant.practitioner_id(index), fhir.practitioner(family, given))
            for index, (family, given) in enumerate(_PRACTITIONERS[tenant.tenant_id])
        ),
    ]
    return make_bundle(
        tenant.tenant_id,
        None,
        [
            fhir.versioned(
                body,
                domain_id=domain_id,
                tenant_id=tenant.tenant_id,
                recorded_at=_BASELINE_RECORDED_AT,
            )
            for domain_id, body in bodies
        ],
    )


def make_bundle(tenant_id: str, patient_id: str | None, resources: list[Resource]) -> CorpusBundle:
    ordered = sorted(
        resources, key=lambda r: (r["resourceType"], r["id"], int(r["meta"]["versionId"]))
    )
    return CorpusBundle(tenant_id, patient_id, tuple(ordered))


def _seed_recorded_at(resource: Resource) -> str:
    match resource["resourceType"]:
        case "Patient":
            return _BASELINE_RECORDED_AT
        case "Encounter":
            return str(resource["period"]["end"])
        case "Condition":
            return str(resource["recordedDate"])
        case _:
            return str(resource["issued"])


class _PatientBuilder:
    """Collects every resource version owned by one patient."""

    def __init__(self, number: int, templates: Templates) -> None:
        self._number = number
        self._patient_id = patient_id_of(number)
        self._coverage_id = f"cov_syn_{number:02d}"
        self._tenant = _Tenant(tenant_of(number))
        self._style = templates[template_family_of(number)]
        self._patient_name = ""
        self._birth_date = datetime.min
        self._resources: list[Resource] = []

    def build(
        self, seed: list[Resource], name: Resource, scenarios: list[tuple[int, Scenario]]
    ) -> CorpusBundle:
        self._add_seed(seed, name)
        self._add_coverage()
        for request_number, scenario in scenarios:
            self._add_request(request_number, scenario)
        return make_bundle(self._tenant.tenant_id, self._patient_id, self._resources)

    def _add(self, domain_id: str, body: Resource, recorded_at: str, version: int = 1) -> None:
        self._resources.append(
            fhir.versioned(
                body,
                domain_id=domain_id,
                tenant_id=self._tenant.tenant_id,
                recorded_at=recorded_at,
                version=version,
            )
        )

    def _add_seed(self, seed: list[Resource], name: Resource) -> None:
        for resource in seed:
            body = resource
            if resource["resourceType"] == "Patient":
                body = {**resource, "name": [name]}
                self._patient_name = f"{' '.join(name['given'])} {name['family']}"
                self._birth_date = datetime.fromisoformat(resource["birthDate"])
            self._add(from_fhir_id(resource["id"]), body, _seed_recorded_at(resource))

    def _add_coverage(self) -> None:
        body = fhir.coverage(
            patient_id=self._patient_id,
            payer_id=self._tenant.payer_id,
            start=COVERAGE_START,
            end=COVERAGE_END.get(self._number, DEFAULT_COVERAGE_END),
        )
        self._add(self._coverage_id, body, f"{COVERAGE_START.isoformat()}T00:00:00+00:00")

    def _add_encounter(self, domain_id: str, start: datetime) -> None:
        end = start + _VISIT_LENGTH
        body = fhir.encounter(
            patient_id=self._patient_id, clinic_id=self._tenant.clinic_id, start=start, end=end
        )
        self._add(domain_id, body, fhir.instant(end))

    def _add_request(self, number: int, scenario: Scenario) -> None:
        requested_at = scenario.requested_at
        encounter_id = f"enc_req_{number:03d}"
        self._add_encounter(encounter_id, requested_at - _VISIT_LEAD)
        self._add(
            request_id_of(number),
            fhir.service_request(
                patient_id=self._patient_id,
                encounter_id=encounter_id,
                requester_id=self._tenant.practitioner_id(number),
                coverage_id=self._coverage_id,
                service=_SERVICES[scenario.family][0],
                authored=requested_at,
            ),
            fhir.instant(requested_at),
        )
        if scenario.report_days_before is not None:
            issued = requested_at - timedelta(days=scenario.report_days_before)
            self._add(
                f"report_req_{number:03d}",
                fhir.prior_report(
                    patient_id=self._patient_id,
                    performer_id=self._tenant.practitioner_id(number),
                    issued=issued,
                    conclusion=self._style["report_conclusion"],
                ),
                fhir.instant(issued),
            )
        if scenario.questionnaire is not None:
            authored = requested_at - timedelta(days=scenario.questionnaire.days_before)
            self._add(
                f"form_req_{number:03d}",
                fhir.intake_response(
                    patient_id=self._patient_id,
                    authored=authored,
                    completed=scenario.questionnaire.completed,
                ),
                fhir.instant(authored),
            )
        self._add_documents(number, scenario, encounter_id)

    def _add_documents(self, number: int, scenario: Scenario, encounter_id: str) -> None:
        specs = [spec for spec in scenario.documents for _ in range(spec.copies)]
        previous: tuple[str, fhir.DocumentContent] | None = None
        for index, spec in enumerate(specs, start=1):
            document_id = f"doc_syn_{number:03d}_{index:02d}"
            created_at = scenario.requested_at - timedelta(days=spec.days_before)
            linked_encounter: str | None = encounter_id
            if spec.kind is DocumentKind.VISIT_NOTE:
                linked_encounter = f"enc_note_{number:03d}_{index:02d}"
                self._add_encounter(linked_encounter, created_at - _VISIT_LENGTH)
            elif spec.kind not in _REQUEST_FORMS:
                linked_encounter = None
            content = self._content(number, scenario, spec, created_at, linked_encounter)
            recorded_at = created_at + spec.recorded_delay

            replaces_id: str | None = None
            if spec.replaces_previous:
                if previous is None:
                    raise ValidationError("A replacement document needs a previous document.")
                replaces_id, old_content = previous
                self._add_document(replaces_id, number, old_content, recorded_at, superseded=True)
            self._add_document(document_id, number, content, recorded_at, replaces_id=replaces_id)
            if spec.signed_after is not None:
                signed = self._content(
                    number, scenario, replace(spec, signed=True), created_at, linked_encounter
                )
                self._add_document(
                    document_id, number, signed, recorded_at + spec.signed_after, amended=True
                )
            previous = (document_id, content)

    def _add_document(
        self,
        document_id: str,
        number: int,
        content: fhir.DocumentContent,
        recorded_at: datetime,
        *,
        amended: bool = False,
        superseded: bool = False,
        replaces_id: str | None = None,
    ) -> None:
        body = fhir.document(
            content,
            patient_id=self._patient_id,
            author_id=self._tenant.practitioner_id(number),
            custodian_id=self._tenant.clinic_id,
            amended=amended,
            superseded=superseded,
            replaces_id=replaces_id,
        )
        version = 2 if amended or superseded else 1
        self._add(document_id, body, fhir.instant(recorded_at), version)

    def _content(
        self,
        number: int,
        scenario: Scenario,
        spec: DocumentSpec,
        created_at: datetime,
        encounter_id: str | None,
    ) -> fhir.DocumentContent:
        type_code, type_display = _DOCUMENT_TYPES[spec.kind]
        service = _SERVICES[scenario.family][int(spec.alternate_service)][1]
        is_form = spec.kind in _REQUEST_FORMS
        date_format = self._style["date_format"]
        values = {
            "patient": self._patient_name,
            "birth_date": self._birth_date.strftime(date_format),
            "service": service,
            "date": created_at.strftime(date_format),
            "practitioner": self._tenant.practitioner_name(number),
        }
        signature = Template(self._style["signed" if spec.signed else "unsigned"])
        values["signature"] = signature.substitute(values)
        return fhir.DocumentContent(
            type_code=type_code,
            type_display=type_display,
            description=f"{type_display}: {service}" if is_form else type_display,
            text=Template(self._style[spec.kind.value]).substitute(values),
            created_at=created_at,
            encounter_id=encounter_id,
            request_id=request_id_of(number) if is_form else None,
            authenticator_id=self._tenant.practitioner_id(number) if spec.signed else None,
        )


def build_corpus(inputs: CorpusInputs) -> Corpus:
    """Build every bundle from the pinned seed, templates and authored scenarios."""
    seed_by_patient: dict[int, list[Resource]] = {}
    names: dict[int, Resource] = {}
    for resource in inputs.seed:
        number = int(from_fhir_id(resource["id"]).split("_")[2])
        seed_by_patient.setdefault(number, []).append(resource)
        if resource["resourceType"] == "Patient":
            names[number] = resource["name"][0]

    scenarios: dict[int, list[tuple[int, Scenario]]] = {}
    for request_number, scenario in enumerate(SCENARIOS, start=1):
        scenarios.setdefault(scenario.patient, []).append((request_number, scenario))
    if scenarios.keys() != seed_by_patient.keys():
        raise ValidationError("Scenarios and seed must cover the same patients.")

    shared = [_shared_bundle(_Tenant(tenant_id)) for tenant_id in TENANTS]
    patients = [
        _PatientBuilder(number, inputs.templates).build(
            seed_by_patient[number], names[NAME_TWINS.get(number, number)], scenarios[number]
        )
        for number in sorted(seed_by_patient)
    ]
    return Corpus(tuple(shared + patients))


def render_corpus(corpus: Corpus) -> dict[str, bytes]:
    """Serialize each bundle as a FHIR collection Bundle, keyed by relative path."""
    return {
        bundle.path: (
            json.dumps(
                {
                    "resourceType": "Bundle",
                    "type": "collection",
                    "entry": [{"resource": resource} for resource in bundle.resources],
                },
                indent=1,
                ensure_ascii=False,
            )
            + "\n"
        ).encode("utf-8")
        for bundle in corpus.bundles
    }


def load_corpus(directory: Path) -> Corpus:
    """Read a rendered corpus back from disk."""
    bundles = []
    for path in sorted(directory.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        bundles.append(
            CorpusBundle(
                tenant_id=path.parent.name,
                patient_id=None if path.stem == "shared" else path.stem,
                resources=tuple(entry["resource"] for entry in payload["entry"]),
            )
        )
    if not bundles:
        raise ValidationError("Corpus directory is empty.")
    return Corpus(tuple(bundles))


def recorded_at(resource: Resource) -> datetime:
    """Return when a resource version became known, independently of server import time."""
    for extension in resource["extension"]:
        if extension["url"] == RECORDED_AT_URL:
            return datetime.fromisoformat(extension["valueInstant"])
    raise ValidationError("Resource has no recorded-at value.")


def state_at(bundle: CorpusBundle, as_of: datetime) -> list[Resource]:
    """Return the latest version of each resource already recorded at ``as_of``."""
    latest: dict[tuple[str, str], Resource] = {}
    for resource in bundle.resources:
        key = (resource["resourceType"], resource["id"])
        if recorded_at(resource) <= as_of and (
            key not in latest or recorded_at(latest[key]) < recorded_at(resource)
        ):
            latest[key] = resource
    return list(latest.values())


def laboratory_document_id(bundle: CorpusBundle) -> str | None:
    """Return the ID of the table that collects the laboratory results of a patient."""
    if bundle.patient_id is None:
        return None
    return bundle.patient_id.replace("patient_", "labdoc_")


def laboratory_panels(bundle: CorpusBundle) -> tuple[list[Resource], list[Resource]]:
    """Return the reports with more than one result, and those results in report order."""
    by_id = {f"{r['resourceType']}/{r['id']}": r for r in bundle.resources}
    panels = [r for r in bundle.resources if len(r.get("result", [])) > 1]
    return panels, [by_id[item["reference"]] for panel in panels for item in panel["result"]]


def narrative_texts(resource: Resource) -> list[str]:
    """Return the free text of a resource, which retrieval will index."""
    texts = [str(resource["conclusion"])] if "conclusion" in resource else []
    for content in resource.get("content", []):
        texts.append(base64.b64decode(content["attachment"]["data"]).decode("utf-8"))
    return texts
