"""Read the records of a cluster, and judge them with the one rule that H1 does not have."""

from __future__ import annotations

import base64
from dataclasses import replace

from careevidence.domain.entities import RequirementStatus
from careevidence.domain.fhir import FhirReference, ResourceType
from careevidence.domain.policy import PolicyRequirement
from careevidence.ingestion.bench.styles import ILLEGIBLE
from careevidence.ingestion.oracle import Candidate, Review, judge
from careevidence.ingestion.synthea import Resource


def document_text(resource: Resource) -> str:
    return base64.b64decode(resource["content"][0]["attachment"]["data"]).decode("utf-8")


def reference_of(resource: Resource) -> FhirReference:
    return FhirReference(
        ResourceType(resource["resourceType"]), resource["id"], resource["meta"]["versionId"]
    )


def illegible_range(text: str) -> tuple[int, int] | None:
    """Return the characters that say that the page cannot be read there."""
    return next(
        ((text.index(m), text.index(m) + len(m)) for m in ILLEGIBLE.values() if m in text), None
    )


def judge_readable(
    review: Review, requirement: PolicyRequirement
) -> tuple[RequirementStatus, list[Candidate]]:
    """Judge as in H1, and tell an unreadable signature from a missing one (spec section 6).

    The form is the right one, but nothing proves the requirement, so there is no evidence.
    """
    status, candidates = judge(review, requirement)
    if status is RequirementStatus.MISSING and requirement.signature_required:
        _, forms = judge(review, replace(requirement, signature_required=False))
        if any(illegible_range(document_text(form.resource)) for form in forms):
            return RequirementStatus.UNVERIFIED, []
    return status, candidates
