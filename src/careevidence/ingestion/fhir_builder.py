"""Pure constructors for the authored FHIR R4 resources of the synthetic corpus."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from careevidence.domain.fhir import to_fhir_id
from careevidence.ingestion.synthea import LOCAL_CODE_SYSTEM, Resource

_BASE = "https://careevidence.example/fhir"
DOMAIN_ID_SYSTEM = f"{_BASE}/identifier/domain-id"
TENANT_SYSTEM = f"{_BASE}/CodeSystem/tenant"
RECORDED_AT_URL = f"{_BASE}/StructureDefinition/recorded-at"
INTAKE_FORM_URL = f"{_BASE}/Questionnaire/intake"
PRIOR_REPORT_CODE = "fict-rep-01"
REFERRAL_FORM_CODE = "fict-doc-referral"
ORDER_FORM_CODE = "fict-doc-order"
VISIT_NOTE_CODE = "fict-doc-note"
_INTAKE_VERSION = "1"
_INTAKE_ITEMS = (
    ("contact", "Preferred contact method", "Postal mail"),
    ("language", "Preferred language for correspondence", "English"),
    ("assistance", "Assistance needed at reception", "None"),
)


@dataclass(frozen=True, slots=True)
class DocumentContent:
    """Everything needed to describe one document version."""

    type_code: str
    type_display: str
    description: str
    text: str
    created_at: datetime
    encounter_id: str | None
    request_id: str | None
    authenticator_id: str | None


def instant(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def reference(resource_type: str, domain_id: str) -> dict[str, str]:
    return {"reference": f"{resource_type}/{to_fhir_id(domain_id)}"}


def concept(code: str, display: str) -> Resource:
    return {
        "coding": [{"system": LOCAL_CODE_SYSTEM, "code": code, "display": display}],
        "text": display,
    }


def versioned(
    resource: Resource, *, domain_id: str, tenant_id: str, recorded_at: str, version: int = 1
) -> Resource:
    """Add identity, tenant, version and recorded-at metadata to a resource body."""
    identifier: Any = {"system": DOMAIN_ID_SYSTEM, "value": domain_id}
    if resource["resourceType"] != "QuestionnaireResponse":  # single identifier in FHIR R4
        identifier = [identifier]
    body = {k: v for k, v in resource.items() if k not in {"resourceType", "id"}}
    return {
        "resourceType": resource["resourceType"],
        "id": to_fhir_id(domain_id),
        "meta": {
            "versionId": str(version),
            "tag": [{"system": TENANT_SYSTEM, "code": tenant_id}],
        },
        "extension": [{"url": RECORDED_AT_URL, "valueInstant": recorded_at}],
        "identifier": identifier,
        **body,
    }


def organization(name: str) -> Resource:
    return {"resourceType": "Organization", "active": True, "name": name}


def practitioner(family: str, given: str) -> Resource:
    return {
        "resourceType": "Practitioner",
        "active": True,
        "name": [{"family": family, "given": [given], "prefix": ["Dr."]}],
    }


def intake_questionnaire() -> Resource:
    return {
        "resourceType": "Questionnaire",
        "url": INTAKE_FORM_URL,
        "version": _INTAKE_VERSION,
        "title": "Fictional administrative intake questionnaire",
        "status": "active",
        "subjectType": ["Patient"],
        "item": [
            {"linkId": link_id, "text": text, "type": "string", "required": True}
            for link_id, text, _ in _INTAKE_ITEMS
        ],
    }


def intake_response(*, patient_id: str, authored: datetime, completed: bool) -> Resource:
    answered = _INTAKE_ITEMS if completed else _INTAKE_ITEMS[:1]
    return {
        "resourceType": "QuestionnaireResponse",
        "questionnaire": f"{INTAKE_FORM_URL}|{_INTAKE_VERSION}",
        "status": "completed" if completed else "in-progress",
        "subject": reference("Patient", patient_id),
        "authored": instant(authored),
        "item": [
            {"linkId": link_id, "text": text, "answer": [{"valueString": answer}]}
            for link_id, text, answer in answered
        ],
    }


def coverage(*, patient_id: str, payer_id: str, start: date, end: date) -> Resource:
    return {
        "resourceType": "Coverage",
        "status": "active",
        "type": concept("fict-plan-01", "Fictional health plan"),
        "beneficiary": reference("Patient", patient_id),
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "payor": [reference("Organization", payer_id)],
    }


def encounter(*, patient_id: str, clinic_id: str, start: datetime, end: datetime) -> Resource:
    return {
        "resourceType": "Encounter",
        "status": "finished",
        "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "AMB"},
        "type": [concept("fict-enc-admin", "Fictional administrative visit")],
        "subject": reference("Patient", patient_id),
        "period": {"start": instant(start), "end": instant(end)},
        "serviceProvider": reference("Organization", clinic_id),
    }


def service_request(
    *,
    patient_id: str,
    encounter_id: str,
    requester_id: str,
    coverage_id: str,
    service: tuple[str, str],
    authored: datetime,
) -> Resource:
    return {
        "resourceType": "ServiceRequest",
        "status": "active",
        "intent": "order",
        "code": concept(*service),
        "subject": reference("Patient", patient_id),
        "encounter": reference("Encounter", encounter_id),
        "authoredOn": instant(authored),
        "requester": reference("Practitioner", requester_id),
        "insurance": [reference("Coverage", coverage_id)],
    }


def prior_report(
    *, patient_id: str, performer_id: str, issued: datetime, conclusion: str
) -> Resource:
    return {
        "resourceType": "DiagnosticReport",
        "status": "final",
        "code": concept(PRIOR_REPORT_CODE, "Fictional prior imaging report"),
        "subject": reference("Patient", patient_id),
        "effectiveDateTime": instant(issued),
        "issued": instant(issued),
        "performer": [reference("Practitioner", performer_id)],
        "conclusion": conclusion,
    }


def document(
    content: DocumentContent,
    *,
    patient_id: str,
    author_id: str,
    custodian_id: str,
    amended: bool = False,
    superseded: bool = False,
    replaces_id: str | None = None,
) -> Resource:
    encoded = content.text.encode("utf-8")
    resource: Resource = {
        "resourceType": "DocumentReference",
        "status": "superseded" if superseded else "current",
        "docStatus": "amended" if amended else "final",
        "type": concept(content.type_code, content.type_display),
        "subject": reference("Patient", patient_id),
        "date": instant(content.created_at),
        "author": [reference("Practitioner", author_id)],
        "custodian": reference("Organization", custodian_id),
        "description": content.description,
        "content": [
            {
                "attachment": {
                    "contentType": "text/plain; charset=utf-8",
                    "data": base64.b64encode(encoded).decode("ascii"),
                    "size": len(encoded),
                    "title": content.type_display,
                }
            }
        ],
    }
    if content.authenticator_id is not None:
        resource["authenticator"] = reference("Practitioner", content.authenticator_id)
    if replaces_id is not None:
        resource["relatesTo"] = [
            {"code": "replaces", "target": reference("DocumentReference", replaces_id)}
        ]
    context: Resource = {}
    if content.encounter_id is not None:
        context["encounter"] = [reference("Encounter", content.encounter_id)]
    if content.request_id is not None:
        context["related"] = [reference("ServiceRequest", content.request_id)]
    if context:
        resource["context"] = context
    return resource
