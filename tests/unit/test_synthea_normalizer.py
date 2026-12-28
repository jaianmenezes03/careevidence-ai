"""Synthea normalization: allowlisted fields, fictional codes and pinned seed integrity."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference, ResourceType, from_fhir_id
from careevidence.ingestion.synthea import (
    LOCAL_CODE_SYSTEM,
    canonical_sha256,
    load_loinc_allowlist,
    load_pin,
    load_seed,
    normalize_export,
)

SYNTHEA_DIR = Path(__file__).resolve().parents[2] / "data" / "synthea"
SNOMED = "http://snomed.info/sct"
LOINC = "http://loinc.org"
APPROVED = frozenset({"4548-4", "58410-2"})


def _concept(system: str, code: str, display: str) -> dict[str, Any]:
    return {"coding": [{"system": system, "code": code, "display": display}], "text": display}


def _bundle(prefix: str) -> dict[str, Any]:
    patient = {"reference": f"urn:uuid:{prefix}-patient"}
    encounter = {"reference": f"urn:uuid:{prefix}-enc"}
    when = "2026-02-01T10:00:00+00:00"
    resources: list[dict[str, Any]] = [
        {
            "resourceType": "Patient",
            "id": f"{prefix}-patient",
            "name": [{"use": "official", "family": "Doe1", "given": ["Ana2"], "prefix": ["Ms."]}],
            "gender": "female",
            "birthDate": "1980-01-01",
            "identifier": [{"system": "ssn", "value": "999-11-2222"}],
            "telecom": [{"system": "phone", "value": "555-000-1111"}],
            "address": [{"line": ["1 Real Street"]}],
            "text": {"div": "narrative"},
        },
        {
            "resourceType": "Encounter",
            "id": f"{prefix}-enc",
            "status": "finished",
            "class": {
                "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
                "code": "AMB",
            },
            "type": [_concept(SNOMED, "185345009", "Licensed encounter text")],
            "subject": {**patient, "display": "Ms. Ana2 Doe1"},
            "period": {"start": when, "end": when},
            "serviceProvider": {"display": "REAL HOSPITAL NAME"},
        },
        {
            "resourceType": "Condition",
            "id": f"{prefix}-cond",
            "code": _concept(SNOMED, "80967001", "Licensed condition text"),
            "clinicalStatus": _concept(
                "http://terminology.hl7.org/CodeSystem/condition-clinical", "active", "Active"
            ),
            "subject": patient,
            "encounter": encounter,
            "onsetDateTime": when,
            "recordedDate": when,
        },
        {
            "resourceType": "Observation",
            "id": f"{prefix}-obs",
            "status": "final",
            "code": _concept(LOINC, "4548-4", "Hemoglobin A1c"),
            "subject": patient,
            "encounter": encounter,
            "effectiveDateTime": when,
            "issued": when,
            "valueQuantity": {
                "value": 6.3,
                "unit": "%",
                "system": "http://unitsofmeasure.org",
                "code": "%",
            },
        },
        {
            "resourceType": "DiagnosticReport",
            "id": f"{prefix}-rep",
            "status": "final",
            "code": _concept(LOINC, "58410-2", "CBC panel"),
            "subject": patient,
            "encounter": encounter,
            "effectiveDateTime": when,
            "issued": when,
            "result": [{"reference": f"urn:uuid:{prefix}-obs", "display": "x"}],
        },
        {"resourceType": "Claim", "id": f"{prefix}-claim"},
    ]
    return {"resourceType": "Bundle", "entry": [{"resource": r} for r in resources]}


def _write_export(directory: Path, *prefixes: str) -> None:
    for prefix in prefixes:
        (directory / f"{prefix}.json").write_text(json.dumps(_bundle(prefix)), encoding="utf-8")
    organizations = {"entry": [{"resource": {"resourceType": "Organization", "id": "o"}}]}
    (directory / "hospitalInformation1.json").write_text(
        json.dumps(organizations), encoding="utf-8"
    )


@pytest.mark.security
def test_only_allowlisted_content_survives(tmp_path: Path) -> None:
    _write_export(tmp_path, "aaa", "bbb")
    text = json.dumps(normalize_export(tmp_path, APPROVED))
    for forbidden in (
        SNOMED,
        "185345009",
        "80967001",
        "Licensed",
        "REAL HOSPITAL",
        "999-11-2222",
        "555-000",
        "Real Street",
        "narrative",
        "Claim",
        "urn:uuid",
    ):
        assert forbidden not in text
    assert LOCAL_CODE_SYSTEM in text
    assert "4548-4" in text


@pytest.mark.unit
def test_normalization_is_stable_and_references_resolve(tmp_path: Path) -> None:
    _write_export(tmp_path, "bbb", "aaa")
    first, second = normalize_export(tmp_path, APPROVED), normalize_export(tmp_path, APPROVED)
    assert canonical_sha256(first) == canonical_sha256(second)
    _assert_references_resolve(first)
    patients = [r["id"] for r in first if r["resourceType"] == "Patient"]
    assert patients == ["patient.syn.01", "patient.syn.02"]


@pytest.mark.unit
def test_invalid_exports_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="no patient"):
        normalize_export(tmp_path, APPROVED)
    bundle = _bundle("aaa")
    bundle["entry"] = [e for e in bundle["entry"] if e["resource"]["resourceType"] != "Encounter"]
    (tmp_path / "aaa.json").write_text(json.dumps(bundle), encoding="utf-8")
    with pytest.raises(ValidationError):
        normalize_export(tmp_path, APPROVED)


def _assert_references_resolve(resources: list[dict[str, Any]]) -> None:
    known = {f"{r['resourceType']}/{r['id']}" for r in resources}
    assert len(known) == len(resources)
    owner = {
        f"{r['resourceType']}/{r['id']}": r.get("subject", {}).get("reference") for r in resources
    }
    for resource in resources:
        from_fhir_id(resource["id"])
        links = [resource[k]["reference"] for k in ("subject", "encounter") if k in resource]
        links += [r["reference"] for r in resource.get("result", [])]
        for link in links:
            assert link in known
            if FhirReference.parse(link).resource_type is not ResourceType.PATIENT:
                assert owner[link] == resource["subject"]["reference"]


@pytest.mark.unit
def test_committed_seed_matches_pin() -> None:
    pin = load_pin(SYNTHEA_DIR / "pin.json")
    seed = load_seed(SYNTHEA_DIR)
    assert canonical_sha256(seed) == pin.normalized_sha256
    assert sum(r["resourceType"] == "Patient" for r in seed) == 12
    _assert_references_resolve(seed)
    text = json.dumps(seed)
    for forbidden in (SNOMED, "ama-assn", "us-npi", "us-ssn", "telecom", "address"):
        assert forbidden not in text


@pytest.mark.unit
def test_tampered_seed_rejected(tmp_path: Path) -> None:
    for name in ("pin.json", "seed.json"):
        (tmp_path / name).write_bytes((SYNTHEA_DIR / name).read_bytes())
    seed = json.loads((tmp_path / "seed.json").read_text(encoding="utf-8"))
    seed[0]["gender"] = "unknown"
    (tmp_path / "seed.json").write_text(json.dumps(seed), encoding="utf-8")
    with pytest.raises(ValidationError, match="checksum"):
        load_seed(tmp_path)


@pytest.mark.security
def test_unreviewed_loinc_code_becomes_fictional(tmp_path: Path) -> None:
    _write_export(tmp_path, "aaa")
    text = json.dumps(normalize_export(tmp_path, frozenset({"4548-4"})))
    assert "4548-4" in text
    assert "58410-2" not in text
    assert "CBC panel" not in text
    assert "fict-assess-001" in text


@pytest.mark.security
def test_committed_seed_has_no_survey_instruments() -> None:
    allowlist = load_loinc_allowlist(SYNTHEA_DIR)
    seed = load_seed(SYNTHEA_DIR)
    used = {
        c["code"] for r in seed for c in r.get("code", {}).get("coding", []) if c["system"] == LOINC
    }
    assert used == allowlist
    text = json.dumps(seed)
    for instrument in ("PHQ", "GAD-7", "HARK", "DAST", "AUDIT", "Questionnaire", "Screening"):
        assert instrument not in text


@pytest.mark.unit
def test_malformed_allowlist_rejected(tmp_path: Path) -> None:
    (tmp_path / "loinc-allowlist.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_loinc_allowlist(tmp_path)
