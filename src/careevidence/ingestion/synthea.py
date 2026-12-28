"""Normalize a pinned Synthea export into a small, redistributable FHIR R4 seed.

Resources are rebuilt from an allowlist of fields. Contact data, identifiers, narrative,
real facility names and SNOMED CT content never reach the output. LOINC codes outside the
reviewed allowlist, such as copyrighted survey instruments, become fictional codes.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Set
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import to_fhir_id

LOCAL_CODE_SYSTEM = "https://careevidence.example/fhir/CodeSystem/fictional"
LOINC_SYSTEM = "http://loinc.org"
_UCUM = "http://unitsofmeasure.org"
_RECENT_ENCOUNTERS = 3
_RECENT_CONDITIONS = 3
_RECENT_REPORTS = 2
_RESULTS_PER_REPORT = 4

type Resource = dict[str, Any]


class SyntheaPin(BaseModel):
    """Exact generator inputs and expected outputs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    release: str
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    embedded_version: str
    jar_url: str = Field(pattern=r"^https://github\.com/synthetichealth/synthea/releases/")
    jar_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    runtime_image: str = Field(pattern=r"^[a-z0-9./-]+@sha256:[0-9a-f]{64}$")
    arguments: tuple[str, ...]
    normalized_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def canonical_sha256(resources: list[Resource]) -> str:
    """Hash resources independently of file formatting."""
    canonical = json.dumps(resources, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def load_pin(path: Path) -> SyntheaPin:
    try:
        return SyntheaPin.model_validate_json(path.read_text(encoding="utf-8"))
    except PydanticValidationError as exc:
        raise ValidationError("Invalid Synthea pin.") from exc


def load_loinc_allowlist(directory: Path) -> frozenset[str]:
    """Return the LOINC codes whose redistribution was reviewed."""
    try:
        payload = json.loads((directory / "loinc-allowlist.json").read_text(encoding="utf-8"))
        return frozenset(payload["codes"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError("Invalid LOINC allowlist.") from exc


def load_seed(directory: Path) -> list[Resource]:
    """Load the committed seed and verify it against the pin."""
    pin = load_pin(directory / "pin.json")
    seed: list[Resource] = json.loads((directory / "seed.json").read_text(encoding="utf-8"))
    if canonical_sha256(seed) != pin.normalized_sha256:
        raise ValidationError("Synthea seed checksum does not match the pin.")
    return seed


@dataclass(frozen=True, slots=True)
class _PatientSelection:
    """Source resources kept for one patient, in output order."""

    patient: Resource
    encounters: list[Resource]
    conditions: list[Resource]
    observations: list[Resource]
    reports: list[Resource]


def _source_id(reference: Resource) -> str:
    return str(reference["reference"]).removeprefix("urn:uuid:")


def _latest(resources: Iterable[Resource], when: Callable[[Resource], str]) -> list[Resource]:
    return sorted(resources, key=lambda r: (when(r), r["id"]), reverse=True)


def _coding(resource: Resource, system: str) -> Resource | None:
    for coding in resource["code"].get("coding", []):
        if coding.get("system") == system:
            return {"system": system, "code": coding["code"], "display": coding["display"]}
    return None


def _select(resources: list[Resource]) -> _PatientSelection:
    by_type: dict[str, list[Resource]] = {}
    for resource in resources:
        by_type.setdefault(resource["resourceType"], []).append(resource)

    measured = {
        o["id"]: o
        for o in by_type.get("Observation", [])
        if o.get("valueQuantity", {}).get("system") == _UCUM and _coding(o, LOINC_SYSTEM)
    }

    def results(report: Resource) -> list[Resource]:
        ids = [_source_id(r) for r in report.get("result", [])]
        return [measured[i] for i in ids if i in measured][:_RESULTS_PER_REPORT]

    candidates = [
        r for r in by_type.get("DiagnosticReport", []) if results(r) and _coding(r, LOINC_SYSTEM)
    ]
    reports = _latest(candidates, lambda r: str(r["issued"]))[:_RECENT_REPORTS]
    observations = {o["id"]: o for report in reports for o in results(report)}
    conditions = _latest(by_type.get("Condition", []), lambda r: str(r["recordedDate"]))[
        :_RECENT_CONDITIONS
    ]

    all_encounters = by_type.get("Encounter", [])
    needed = {_source_id(r["encounter"]) for r in [*reports, *conditions, *observations.values()]}
    needed |= {
        e["id"]
        for e in _latest(all_encounters, lambda r: str(r["period"]["start"]))[:_RECENT_ENCOUNTERS]
    }
    encounters = [e for e in all_encounters if e["id"] in needed]
    if not encounters or len(encounters) != len(needed):
        raise ValidationError("Synthea export has missing encounters.")

    return _PatientSelection(
        patient=by_type["Patient"][0],
        encounters=sorted(encounters, key=lambda r: (r["period"]["start"], r["id"])),
        conditions=sorted(conditions, key=lambda r: (r["recordedDate"], r["id"])),
        observations=sorted(observations.values(), key=lambda r: (r["issued"], r["id"])),
        reports=sorted(reports, key=lambda r: (r["issued"], r["id"])),
    )


def _fictional_catalog(codes: Iterable[str], prefix: str, label: str) -> dict[str, Resource]:
    """Replace source codes with ordinal local ones that carry no licensed content."""
    return {
        code: {
            "system": LOCAL_CODE_SYSTEM,
            "code": f"{prefix}-{index:03d}",
            "display": f"Fictional {label} {index:03d}",
        }
        for index, code in enumerate(sorted(set(codes)), start=1)
    }


def _first_code(concept: Resource) -> str:
    return str(concept["coding"][0]["code"])


def _measure_code(resource: Resource, fictional: dict[str, Resource]) -> Resource:
    """Keep a reviewed LOINC coding, or return the fictional code that replaces it."""
    coding = _coding(resource, LOINC_SYSTEM) or {}
    return fictional.get(coding["code"], coding)


def _concept(coding: Resource) -> Resource:
    return {"coding": [coding], "text": coding["display"]}


def _status(concept: Resource) -> Resource:
    coding = concept["coding"][0]
    return {"coding": [{"system": coding["system"], "code": coding["code"]}]}


def _build_patient(
    number: int,
    selection: _PatientSelection,
    condition_codes: dict[str, Resource],
    encounter_codes: dict[str, Resource],
    assessment_codes: dict[str, Resource],
) -> list[Resource]:
    patient_id = to_fhir_id(f"patient_syn_{number:02d}")
    subject = {"reference": f"Patient/{patient_id}"}

    def assign(kind: str, items: list[Resource]) -> dict[str, str]:
        return {
            item["id"]: to_fhir_id(f"{kind}_syn_{number:02d}_{index:02d}")
            for index, item in enumerate(items, start=1)
        }

    encounter_ids = assign("enc", selection.encounters)
    condition_ids = assign("cond", selection.conditions)
    observation_ids = assign("obs", selection.observations)
    report_ids = assign("report", selection.reports)

    def encounter_of(item: Resource) -> Resource:
        return {"reference": f"Encounter/{encounter_ids[_source_id(item['encounter'])]}"}

    name = selection.patient["name"][0]
    output: list[Resource] = [
        {
            "resourceType": "Patient",
            "id": patient_id,
            "name": [{"family": name["family"], "given": list(name["given"])}],
            "gender": selection.patient["gender"],
            "birthDate": selection.patient["birthDate"],
        }
    ]
    output += [
        {
            "resourceType": "Encounter",
            "id": encounter_ids[e["id"]],
            "status": e["status"],
            "class": {"system": e["class"]["system"], "code": e["class"]["code"]},
            "type": [_concept(encounter_codes[_first_code(e["type"][0])])],
            "subject": subject,
            "period": {"start": e["period"]["start"], "end": e["period"]["end"]},
        }
        for e in selection.encounters
    ]
    output += [
        {
            "resourceType": "Condition",
            "id": condition_ids[c["id"]],
            "clinicalStatus": _status(c["clinicalStatus"]),
            "code": _concept(condition_codes[_first_code(c["code"])]),
            "subject": subject,
            "encounter": encounter_of(c),
            "onsetDateTime": c["onsetDateTime"],
            "recordedDate": c["recordedDate"],
        }
        for c in selection.conditions
    ]
    output += [
        {
            "resourceType": "Observation",
            "id": observation_ids[o["id"]],
            "status": o["status"],
            "code": _concept(_measure_code(o, assessment_codes)),
            "subject": subject,
            "encounter": encounter_of(o),
            "effectiveDateTime": o["effectiveDateTime"],
            "issued": o["issued"],
            "valueQuantity": {
                k: o["valueQuantity"][k] for k in ("value", "unit", "system", "code")
            },
        }
        for o in selection.observations
    ]
    output += [
        {
            "resourceType": "DiagnosticReport",
            "id": report_ids[r["id"]],
            "status": r["status"],
            "code": _concept(_measure_code(r, assessment_codes)),
            "subject": subject,
            "encounter": encounter_of(r),
            "effectiveDateTime": r["effectiveDateTime"],
            "issued": r["issued"],
            "result": [
                {"reference": f"Observation/{observation_ids[_source_id(link)]}"}
                for link in r["result"]
                if _source_id(link) in observation_ids
            ],
        }
        for r in selection.reports
    ]
    return output


def normalize_export(directory: Path, approved_loinc: Set[str]) -> list[Resource]:
    """Build the normalized seed from a Synthea ``fhir`` export directory."""
    try:
        selections: list[_PatientSelection] = []
        for path in sorted(directory.glob("*.json")):
            bundle = json.loads(path.read_text(encoding="utf-8"))
            resources = [entry["resource"] for entry in bundle["entry"]]
            if any(r["resourceType"] == "Patient" for r in resources):
                selections.append(_select(resources))
        if not selections:
            raise ValidationError("Synthea export has no patient bundles.")
        selections.sort(key=lambda s: str(s.patient["id"]))

        condition_codes = _fictional_catalog(
            (_first_code(c["code"]) for s in selections for c in s.conditions),
            "fict-cond",
            "condition",
        )
        encounter_codes = _fictional_catalog(
            (_first_code(e["type"][0]) for s in selections for e in s.encounters),
            "fict-enc",
            "encounter type",
        )
        measured_codes = {
            str((_coding(r, LOINC_SYSTEM) or {})["code"])
            for s in selections
            for r in [*s.observations, *s.reports]
        }
        assessment_codes = _fictional_catalog(
            measured_codes - approved_loinc, "fict-assess", "assessment"
        )
        return [
            resource
            for number, selection in enumerate(selections, start=1)
            for resource in _build_patient(
                number, selection, condition_codes, encounter_codes, assessment_codes
            )
        ]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValidationError("Synthea export has an unexpected structure.") from exc
