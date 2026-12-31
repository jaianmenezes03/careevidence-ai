"""Pure functions that read ownership, time and a minimal view from raw FHIR resources."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime, time
from typing import Any

from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.fhir import (
    RECORDED_AT_URL,
    TENANT_SYSTEM,
    FhirReference,
    ResourceType,
    ResourceView,
    SourcePointer,
    from_fhir_id,
)

type Resource = dict[str, Any]

SOURCE_SYSTEM = "careevidence-synthetic"
TENANT_SHARED_TYPES = frozenset(
    {ResourceType.ORGANIZATION, ResourceType.PRACTITIONER, ResourceType.QUESTIONNAIRE}
)
_ATTACHMENT_DATA = re.compile(r"/content/(?:0|[1-9][0-9]*)/attachment/data")
_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]*")
_SERVER_MANAGED_META = frozenset({"versionId", "lastUpdated"})


def owner_of(resource: Resource) -> tuple[str, str | None] | None:
    """Return (tenant, patient), with no patient for shared types, or None when unclear."""
    try:
        resource_type = ResourceType(resource["resourceType"])
        tenants = [t["code"] for t in resource["meta"]["tag"] if t.get("system") == TENANT_SYSTEM]
        if len(tenants) != 1:
            return None
        if resource_type in TENANT_SHARED_TYPES:
            return str(tenants[0]), None
        if resource_type is ResourceType.PATIENT:
            return str(tenants[0]), from_fhir_id(resource["id"])
        field = "beneficiary" if resource_type is ResourceType.COVERAGE else "subject"
        patient = FhirReference.parse(resource[field]["reference"])
        if patient.resource_type is not ResourceType.PATIENT:
            return None
        return str(tenants[0]), from_fhir_id(patient.resource_id)
    except (AttributeError, KeyError, TypeError, ValueError, ValidationError):
        return None


def content_sha256(resource: Resource) -> str:
    """Hash canonical content without the metadata a FHIR server assigns on import."""
    meta = {k: v for k, v in resource.get("meta", {}).items() if k not in _SERVER_MANAGED_META}
    if str(meta.get("source", "")).startswith("#"):
        del meta["source"]  # HAPI stores its request ID here when a record declares no source
    canonical = json.dumps({**resource, "meta": meta}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _coding(concept: Resource) -> tuple[str, str]:
    coding = concept["coding"][0]
    return str(coding["code"]), str(coding["display"])


def _named_code(resource: Resource) -> dict[str, str]:
    code, name = _coding(resource["code"])
    return {"code": code, "name": name}


def _observation(resource: Resource) -> dict[str, str]:
    quantity = resource["valueQuantity"]
    return {**_named_code(resource), "value": str(quantity["value"]), "unit": quantity["unit"]}


def _document(resource: Resource) -> dict[str, str]:
    code, name = _coding(resource["type"])
    attachment = resource["content"][0]["attachment"]
    return {
        "code": code,
        "name": name,
        "description": resource["description"],
        "document_status": resource["docStatus"],
        "signed": "true" if "authenticator" in resource else "false",
        "content_type": attachment["contentType"],
        "size": str(attachment["size"]),
    }


def _encounter(resource: Resource) -> dict[str, str]:
    code, name = _coding(resource["type"][0])
    return {"code": code, "name": name, **resource["period"]}


def _practitioner(resource: Resource) -> dict[str, str]:
    name = resource["name"][0]
    return {"name": " ".join([*name.get("prefix", []), *name["given"], name["family"]])}


# Patient names and document text are left out on purpose: callers that need them must ask
# for a specific, audited read instead of receiving them in every listing.
_ATTRIBUTES: Mapping[ResourceType, Callable[[Resource], dict[str, str]]] = {
    ResourceType.PATIENT: lambda r: {"gender": r["gender"], "birth_date": r["birthDate"]},
    ResourceType.ENCOUNTER: _encounter,
    ResourceType.SERVICE_REQUEST: _named_code,
    ResourceType.OBSERVATION: _observation,
    ResourceType.DIAGNOSTIC_REPORT: _named_code,
    ResourceType.CONDITION: _named_code,
    ResourceType.DOCUMENT_REFERENCE: _document,
    ResourceType.COVERAGE: lambda r: dict(r["period"]),
    ResourceType.ORGANIZATION: lambda r: {"name": r["name"]},
    ResourceType.PRACTITIONER: _practitioner,
    ResourceType.QUESTIONNAIRE: lambda r: {"name": r["title"], "version": r["version"]},
    ResourceType.QUESTIONNAIRE_RESPONSE: lambda r: {"questionnaire": r["questionnaire"]},
}

_EFFECTIVE_FIELD: Mapping[ResourceType, str] = {
    ResourceType.SERVICE_REQUEST: "authoredOn",
    ResourceType.OBSERVATION: "effectiveDateTime",
    ResourceType.DIAGNOSTIC_REPORT: "effectiveDateTime",
    ResourceType.CONDITION: "onsetDateTime",
    ResourceType.DOCUMENT_REFERENCE: "date",
    ResourceType.QUESTIONNAIRE_RESPONSE: "authored",
}


def _effective_at(resource_type: ResourceType, resource: Resource) -> datetime | None:
    if resource_type in {ResourceType.ENCOUNTER, ResourceType.COVERAGE}:
        value = resource["period"]["start"]
    elif resource_type in _EFFECTIVE_FIELD:
        value = resource[_EFFECTIVE_FIELD[resource_type]]
    else:
        return None
    parsed = datetime.fromisoformat(value)
    if "T" not in value:  # a FHIR date has no time zone; use the start of the day in UTC
        return datetime.combine(parsed.date(), time.min, tzinfo=UTC)
    return parsed


def _recorded_at(resource: Resource) -> datetime:
    values = [e["valueInstant"] for e in resource["extension"] if e["url"] == RECORDED_AT_URL]
    if len(values) != 1:
        raise ValueError("expected one recorded-at value")
    return datetime.fromisoformat(values[0])


def _links(value: Any) -> Iterator[FhirReference]:
    if isinstance(value, dict):
        if isinstance(value.get("reference"), str):
            yield FhirReference.parse(value["reference"])
        for child in value.values():
            yield from _links(child)
    elif isinstance(value, list):
        for child in value:
            yield from _links(child)


def project(resource: Resource) -> ResourceView:
    """Build the minimal view of a resource, or fail without echoing its content."""
    try:
        resource_type = ResourceType(resource["resourceType"])
        attributes = _ATTRIBUTES[resource_type](resource)
        return ResourceView(
            pointer=SourcePointer(
                reference=FhirReference(
                    resource_type, resource["id"], resource["meta"]["versionId"]
                ),
                source_system=SOURCE_SYSTEM,
                content_sha256=content_sha256(resource),
                recorded_at=_recorded_at(resource),
                effective_at=_effective_at(resource_type, resource),
            ),
            status=resource.get("status"),
            attributes=tuple(sorted(attributes.items())),
            links=tuple(dict.fromkeys(_links(resource))),
        )
    except (
        AttributeError,
        KeyError,
        IndexError,
        RecursionError,
        TypeError,
        ValueError,
        ValidationError,
    ) as exc:
        raise UpstreamDataError from exc


def quoted_value(resource: Resource, json_pointer: str) -> str:
    """Return the value at a JSON pointer as text, or fail without echoing the resource.

    The text of an attachment is decoded. Anything but a string is written as JSON.
    """
    try:
        value: Any = resource
        for part in json_pointer.split("/")[1:]:
            key = part.replace("~1", "/").replace("~0", "~")
            if isinstance(value, list):
                if _ARRAY_INDEX.fullmatch(key) is None:
                    raise UpstreamDataError
                value = value[int(key)]
            else:
                value = value[key]
        if _ATTACHMENT_DATA.fullmatch(json_pointer):
            return base64.b64decode(value, validate=True).decode("utf-8")
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise UpstreamDataError from exc
