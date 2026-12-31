"""Evidence read for the citation viewer."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.problems import problem_responses
from careevidence.api.run_scope import InRun
from careevidence.application.evidence import VerifiedEvidence
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PageLocator

router = APIRouter(prefix="/v1/evidence", tags=["evidence"])


class PageLocatorDTO(BaseModel):
    """``box`` is left, top, right and bottom, from 0 to 1, on the page as shown.

    ``span`` counts characters inside the text block, or inside the cell when there is one.
    """

    kind: Literal["page"] = "page"
    page: int
    box: tuple[float, float, float, float]
    cell: tuple[int, int] | None
    span: tuple[int, int]


class FhirLocatorDTO(BaseModel):
    """``reference`` names the exact version, and ``json_pointer`` the value inside it."""

    kind: Literal["fhir"] = "fhir"
    reference: str
    json_pointer: str


class PolicyLocatorDTO(BaseModel):
    """``section`` is the ID of the requirement."""

    kind: Literal["policy"] = "policy"
    policy_id: str
    revision: str
    section: str
    effective_from: datetime


type LocatorDTO = Annotated[
    PageLocatorDTO | FhirLocatorDTO | PolicyLocatorDTO, Field(discriminator="kind")
]


class EvidenceDTO(BaseModel):
    """A date is null when the source does not say it. A document has no stored title yet."""

    evidence_id: str
    source_id: str
    source_title: str | None
    source_version: str
    source_sha256: str
    quote: str
    recorded_at: datetime | None
    effective_at: datetime | None
    supersedes: str | None
    locator: LocatorDTO


def _to_dto(found: VerifiedEvidence) -> EvidenceDTO:
    evidence, source = found.evidence, found.source
    return EvidenceDTO(
        evidence_id=evidence.evidence_id,
        source_id=evidence.source_id,
        source_title=source.title,
        source_version=evidence.source_version,
        source_sha256=evidence.source_sha256,
        quote=source.quote,
        recorded_at=source.recorded_at,
        effective_at=source.effective_at,
        supersedes=source.supersedes,
        locator=_locator_dto(evidence),
    )


def _locator_dto(evidence: EvidenceRef) -> PageLocatorDTO | FhirLocatorDTO | PolicyLocatorDTO:
    locator = evidence.locator
    if isinstance(locator, PageLocator):
        return PageLocatorDTO(
            page=locator.page,
            box=locator.box.as_tuple(),
            cell=locator.cell,
            span=(locator.span_start, locator.span_end),
        )
    if isinstance(locator, FhirLocator):
        return FhirLocatorDTO(reference=str(locator.reference), json_pointer=locator.json_pointer)
    return PolicyLocatorDTO(
        policy_id=locator.policy_id,
        revision=locator.revision,
        section=locator.section,
        effective_from=locator.effective_from,
    )


@router.get(
    "/{evidence_id}", response_model=EvidenceDTO, responses=problem_responses(401, 404, 502)
)
def get_evidence(
    evidence_id: str, request: Request, response: Response, scope: InRun
) -> EvidenceDTO:
    """Return the exact quote and its place, checked again against its source."""
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    found = open_reads().evidence.execute(scope.actor, evidence_id, run_id=scope.run_id)
    response.headers["Cache-Control"] = "private, no-store"
    return _to_dto(found)
