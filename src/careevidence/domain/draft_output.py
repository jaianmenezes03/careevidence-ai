"""Write a draft in the format that the evaluation reads (``draft_output.v1.json``)."""

from __future__ import annotations

from datetime import UTC

from careevidence.domain.draft import DocumentationDraft
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PageLocator, PolicyLocator


def to_draft_output(draft: DocumentationDraft) -> dict[str, object]:
    """Return plain JSON values. Evidence cited by several requirements is written once."""
    citations = {ref.evidence_id: ref for result in draft.requirements for ref in result.evidence}
    return {
        "abstained": draft.abstained,
        "policy_id": draft.policy.policy_id if draft.policy else None,
        "policy_revision": draft.policy.revision if draft.policy else None,
        "requirements": [
            {"requirement_id": result.requirement_id, "status": result.status.value}
            for result in draft.requirements
        ],
        "citations": [_citation(ref) for ref in citations.values()],
    }


def _citation(ref: EvidenceRef) -> dict[str, object]:
    return {
        "evidence_id": ref.evidence_id,
        "tenant_id": ref.tenant_id,
        "patient_id": ref.patient_id,
        "source_id": ref.source_id,
        "source_version": ref.source_version,
        "source_sha256": ref.source_sha256,
        "location": _location(ref.locator),
    }


def _location(locator: PageLocator | FhirLocator | PolicyLocator) -> dict[str, object]:
    match locator:
        case PageLocator():
            return {
                "kind": "page",
                "page": locator.page,
                "box": list(locator.box.as_tuple()),
                "quote": locator.quote,
                "span_start": locator.span_start,
                "span_end": locator.span_end,
                "cell": list(locator.cell) if locator.cell else None,
            }
        case FhirLocator():
            return {
                "kind": "fhir",
                "reference": str(locator.reference),
                "json_pointer": locator.json_pointer,
            }
        case PolicyLocator():
            return {
                "kind": "policy",
                "policy_id": locator.policy_id,
                "revision": locator.revision,
                "section": locator.section,
                "effective_from": locator.effective_from.astimezone(UTC).isoformat(),
            }
