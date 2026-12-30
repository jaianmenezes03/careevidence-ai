"""Derive, serialize and load ground-truth labels for the synthetic requests.

Labels come from typed policy requirements and structured FHIR fields known at review time.
Several evidence items under a PRESENT requirement are alternatives: any of them suffices.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from careevidence.domain.bench import DOCUMENT_TEXT_PATH
from careevidence.domain.dataset import (
    DatasetSplit,
    ExpectedRequirement,
    GoldEvidence,
    OracleCase,
)
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference, ResourceType, to_fhir_id
from careevidence.domain.policy import EvidenceKind, PolicyRequirement
from careevidence.ingestion import fhir_builder as fhir
from careevidence.ingestion.corpus import (
    Corpus,
    CorpusBundle,
    patient_id_of,
    request_id_of,
    state_at,
)
from careevidence.ingestion.policies import PolicyRegistry
from careevidence.ingestion.scenarios import SCENARIOS, Scenario, template_family_of, tenant_of
from careevidence.ingestion.synthea import Resource

_QUERY = "Prepare the administrative documentation checklist for this request."
_PATH = re.compile(r"\$(?:\.[A-Za-z]+(?:\[\d+\])?)+")
_PATH_STEP = re.compile(r"\.([A-Za-z]+)(?:\[(\d+)\])?")


@dataclass(frozen=True, slots=True)
class SplitAssignment:
    group_id: str
    split: DatasetSplit


@dataclass(frozen=True, slots=True)
class Review:
    """Records visible when one request is reviewed."""

    request_reference: str
    encounter: dict[str, str]
    service: str
    requested_at: datetime
    records: list[Resource]


@dataclass(frozen=True, slots=True)
class Candidate:
    """One record that satisfies a requirement, and the service it names, if any."""

    resource: Resource
    json_path: str
    claim: str | None = None


def resolve_json_path(resource: Resource, path: str) -> Any:
    """Resolve the simple ``$.field[index].field`` paths used by gold evidence."""
    if _PATH.fullmatch(path) is None:
        raise ValidationError("Unsupported JSON path.")
    value: Any = resource
    try:
        for name, index in _PATH_STEP.findall(path):
            value = value[name]
            if index:
                value = value[int(index)]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValidationError("JSON path does not resolve.") from exc
    return value


def _is_recent(value: str, review: Review, max_age_days: int | None) -> bool:
    age = review.requested_at - datetime.fromisoformat(value)
    return timedelta(0) <= age and (max_age_days is None or age <= timedelta(days=max_age_days))


def _of_type(review: Review, resource_type: ResourceType) -> list[Resource]:
    return [r for r in review.records if r["resourceType"] == resource_type.value]


def _code(resource: Resource, field: str) -> str:
    return str(resource[field]["coding"][0]["code"])


def _coverage(review: Review, _requirement: PolicyRequirement) -> list[Candidate]:
    day = review.requested_at.date()
    return [
        Candidate(r, "$.period")
        for r in _of_type(review, ResourceType.COVERAGE)
        if r["status"] == "active"
        and date.fromisoformat(r["period"]["start"]) <= day
        and day <= date.fromisoformat(r["period"]["end"])
    ]


def _documents(review: Review, type_code: str) -> list[Resource]:
    return [
        r
        for r in _of_type(review, ResourceType.DOCUMENT_REFERENCE)
        if r["status"] == "current" and _code(r, "type") == type_code
    ]


def _is_about(document: Resource, review: Review) -> bool:
    """A form names its request, or it only names the encounter in which the request was made."""
    context = document.get("context", {})
    if "related" in context:
        return {"reference": review.request_reference} in context["related"]
    return review.encounter in context.get("encounter", [])


def _request_form(type_code: str) -> Callable[[Review, PolicyRequirement], list[Candidate]]:
    def find(review: Review, requirement: PolicyRequirement) -> list[Candidate]:
        return [
            Candidate(r, DOCUMENT_TEXT_PATH, claim=str(r["description"]).split(": ", 1)[1])
            for r in _documents(review, type_code)
            if _is_about(r, review) and (not requirement.signature_required or "authenticator" in r)
        ]

    return find


def _visit_note(review: Review, requirement: PolicyRequirement) -> list[Candidate]:
    return [
        Candidate(r, DOCUMENT_TEXT_PATH)
        for r in _documents(review, fhir.VISIT_NOTE_CODE)
        if _is_recent(r["date"], review, requirement.max_age_days)
    ]


def _imaging_report(review: Review, requirement: PolicyRequirement) -> list[Candidate]:
    return [
        Candidate(r, "$.issued")
        for r in _of_type(review, ResourceType.DIAGNOSTIC_REPORT)
        if r["status"] == "final"
        and _code(r, "code") == fhir.PRIOR_REPORT_CODE
        and _is_recent(r["issued"], review, requirement.max_age_days)
    ]


def _questionnaire(review: Review, requirement: PolicyRequirement) -> list[Candidate]:
    return [
        Candidate(r, "$.authored")
        for r in _of_type(review, ResourceType.QUESTIONNAIRE_RESPONSE)
        if r["status"] == "completed"
        and _is_recent(r["authored"], review, requirement.max_age_days)
    ]


_FINDERS: Mapping[EvidenceKind, Callable[[Review, PolicyRequirement], list[Candidate]]] = {
    EvidenceKind.COVERAGE_RECORD: _coverage,
    EvidenceKind.REFERRAL: _request_form(fhir.REFERRAL_FORM_CODE),
    EvidenceKind.ORDER_FORM: _request_form(fhir.ORDER_FORM_CODE),
    EvidenceKind.CLINICAL_NOTE: _visit_note,
    EvidenceKind.DIAGNOSTIC_REPORT: _imaging_report,
    EvidenceKind.QUESTIONNAIRE: _questionnaire,
}


def review_request(records: list[Resource], request_id: str) -> Review:
    """Gather what a reviewer sees about one request among the visible records."""
    request = next(
        r
        for r in records
        if r["resourceType"] == "ServiceRequest" and r["id"] == to_fhir_id(request_id)
    )
    return Review(
        request_reference=f"ServiceRequest/{request['id']}",
        encounter=request["encounter"],
        service=str(request["code"]["text"]),
        requested_at=datetime.fromisoformat(request["authoredOn"]),
        records=records,
    )


def judge(
    review: Review, requirement: PolicyRequirement
) -> tuple[RequirementStatus, list[Candidate]]:
    """Return the status of a requirement and every record that supports it."""
    candidates = _FINDERS[requirement.evidence_kind](review, requirement)
    claims = {c.claim for c in candidates if c.claim is not None}
    if len(claims) > 1:
        return RequirementStatus.CONTRADICTORY, candidates
    if not candidates or (claims and claims != {review.service}):
        return RequirementStatus.MISSING, []
    return RequirementStatus.PRESENT, candidates


def _label(review: Review, requirement: PolicyRequirement, id_prefix: str) -> ExpectedRequirement:
    status, candidates = judge(review, requirement)
    return ExpectedRequirement(
        requirement_id=requirement.requirement_id,
        status=status,
        gold_evidence=tuple(
            GoldEvidence(
                evidence_id=f"{id_prefix}_{index:02d}",
                reference=FhirReference(
                    ResourceType(c.resource["resourceType"]),
                    c.resource["id"],
                    c.resource["meta"]["versionId"],
                ),
                json_path=c.json_path,
            )
            for index, c in enumerate(candidates, start=1)
        ),
    )


def _derive_case(
    number: int,
    scenario: Scenario,
    bundle: CorpusBundle,
    policies: PolicyRegistry,
    assignment: SplitAssignment,
) -> OracleCase:
    request_id = request_id_of(number)
    review = review_request(state_at(bundle, scenario.as_of), request_id)
    policy_id = f"fictional-policy-{scenario.family.value}"
    revision = policies.resolve(policy_id, scenario.as_of)
    requirements = () if revision is None else revision.requirements
    return OracleCase(
        case_id=f"case_syn_{number:03d}",
        tenant_id=tenant_of(scenario.patient),
        patient_id=patient_id_of(scenario.patient),
        request_id=request_id,
        policy_id=policy_id,
        policy_revision=None if revision is None else revision.revision,
        as_of=scenario.as_of,
        template_family=template_family_of(scenario.patient),
        source_group_id=assignment.group_id,
        split=assignment.split,
        expected=tuple(
            _label(review, requirement, f"ev_syn_{number:03d}_{index}")
            for index, requirement in enumerate(requirements, start=1)
        ),
        slice_tags=scenario.slice_tags,
    )


def derive_oracle(
    corpus: Corpus, policies: PolicyRegistry, assignments: Mapping[str, SplitAssignment]
) -> tuple[OracleCase, ...]:
    """Label every authored request from the records known at its review time."""
    bundles = {b.patient_id: b for b in corpus.bundles if b.patient_id is not None}
    return tuple(
        _derive_case(
            number,
            scenario,
            bundles[patient_id_of(scenario.patient)],
            policies,
            assignments[patient_id_of(scenario.patient)],
        )
        for number, scenario in enumerate(SCENARIOS, start=1)
    )


def oracle_payload(case: OracleCase) -> dict[str, Any]:
    """Return the fields of version 1. The labels of the bench add those of version 2."""
    return {
        "schema_version": 1,
        "case_id": case.case_id,
        "tenant_id": case.tenant_id,
        "patient_id": case.patient_id,
        "request_id": case.request_id,
        "policy_id": case.policy_id,
        "policy_revision": case.policy_revision,
        "as_of": case.as_of.isoformat(),
        "query": _QUERY,
        "expected_requirements": [
            {
                "requirement_id": e.requirement_id,
                "status": e.status.value,
                "gold_evidence_ids": [g.evidence_id for g in e.gold_evidence],
                "gold_evidence": [
                    {
                        "evidence_id": g.evidence_id,
                        "reference": str(g.reference),
                        "json_path": g.json_path,
                    }
                    for g in e.gold_evidence
                ],
            }
            for e in case.expected
        ],
        "slice_tags": list(case.slice_tags),
        "split": case.split.value,
        "template_family": case.template_family,
        "source_group_id": case.source_group_id,
    }


def _must_abstain(payload: dict[str, Any]) -> bool | None:
    """Return the label of version 2, or None for version 1, which does not have it."""
    version = payload["schema_version"]
    if type(version) is not int or version not in (1, 2):
        raise ValueError("unknown schema version")
    if version == 1:
        if "must_abstain" in payload:
            raise ValueError("a field of version 2 in version 1")
        return None
    value = payload["must_abstain"]
    if type(value) is not bool:
        raise ValueError("must_abstain is not a boolean")
    for requirement in payload["expected_requirements"]:
        _require_same_meaning(requirement)
    return value


def _require_same_meaning(requirement: dict[str, Any]) -> None:
    """Refuse alternatives that ``ExpectedRequirement`` would read with another meaning.

    It holds a flat list: any item is enough when PRESENT, and all of them count when
    CONTRADICTORY. Evidence that needs two sources together does not fit, and without this check
    one of them would pass as enough.
    """
    ids = sorted(item["evidence_id"] for item in requirement["gold_evidence"])
    if requirement["status"] == RequirementStatus.PRESENT:
        expected = [[evidence_id] for evidence_id in ids]
    else:
        expected = [ids] if ids else []
    if sorted(sorted(group) for group in requirement["alternatives"]) != expected:
        raise ValidationError("The oracle has alternatives that cannot be represented yet.")


def oracle_from_payload(payload: dict[str, Any]) -> OracleCase:
    """Read the fields that ``OracleCase`` can hold, from version 1 or 2."""
    return OracleCase(
        must_abstain=_must_abstain(payload),
        case_id=payload["case_id"],
        tenant_id=payload["tenant_id"],
        patient_id=payload["patient_id"],
        request_id=payload["request_id"],
        policy_id=payload["policy_id"],
        policy_revision=payload["policy_revision"],
        as_of=datetime.fromisoformat(payload["as_of"]),
        template_family=payload["template_family"],
        source_group_id=payload["source_group_id"],
        split=DatasetSplit(payload["split"]),
        expected=tuple(
            ExpectedRequirement(
                requirement_id=e["requirement_id"],
                status=RequirementStatus(e["status"]),
                gold_evidence=tuple(
                    GoldEvidence(
                        g["evidence_id"], FhirReference.parse(g["reference"]), g["json_path"]
                    )
                    for g in e["gold_evidence"]
                ),
            )
            for e in payload["expected_requirements"]
        ),
        slice_tags=tuple(payload["slice_tags"]),
    )


def render_oracle(cases: tuple[OracleCase, ...]) -> dict[str, bytes]:
    """Render one JSONL file per split, so the test labels stay in a file of their own."""
    return {
        f"{split.value}.jsonl": "".join(
            json.dumps(oracle_payload(c), sort_keys=True) + "\n" for c in cases if c.split is split
        ).encode("utf-8")
        for split in DatasetSplit
    }


def parse_oracle(content: bytes) -> tuple[OracleCase, ...]:
    """Parse the bytes of one split file, in the order of its lines.

    A caller that checked a hash parses the bytes it checked, without reading the file again.
    It reads versions 1 and 2. The fields of version 2 that ``OracleCase`` cannot hold yet, such
    as the queries and the quotes, are not returned.
    """
    try:
        return tuple(
            oracle_from_payload(json.loads(line)) for line in content.decode("utf-8").splitlines()
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError("Malformed oracle file.") from exc


def load_oracle(directory: Path) -> tuple[OracleCase, ...]:
    """Load every split file, ordered by case ID."""
    cases = [case for path in directory.glob("*.jsonl") for case in parse_oracle(path.read_bytes())]
    if not cases:
        raise ValidationError("Oracle is empty.")
    return tuple(sorted(cases, key=lambda c: c.case_id))
