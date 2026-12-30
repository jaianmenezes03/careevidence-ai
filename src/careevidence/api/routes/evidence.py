"""Evidence read for the citation viewer."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.identity import resolve_actor
from careevidence.api.problems import problem_responses
from careevidence.application.evidence import VerifiedEvidence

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


class EvidenceDTO(BaseModel):
    """``source_title`` is null until documents have a stored title."""

    evidence_id: str
    source_id: str
    source_title: str | None
    source_version: str
    source_sha256: str
    quote: str
    recorded_at: datetime
    effective_at: datetime | None
    supersedes: str | None
    locator: PageLocatorDTO


def _to_dto(found: VerifiedEvidence) -> EvidenceDTO:
    evidence, locator, version = found.evidence, found.locator, found.version
    return EvidenceDTO(
        evidence_id=evidence.evidence_id,
        source_id=evidence.source_id,
        source_title=None,
        source_version=evidence.source_version,
        source_sha256=evidence.source_sha256,
        quote=locator.quote,
        recorded_at=version.recorded_at,
        effective_at=version.effective_at,
        supersedes=version.supersedes,
        locator=PageLocatorDTO(
            page=locator.page,
            box=locator.box.as_tuple(),
            cell=locator.cell,
            span=(locator.span_start, locator.span_end),
        ),
    )


@router.get(
    "/{evidence_id}", response_model=EvidenceDTO, responses=problem_responses(401, 404, 502)
)
def get_evidence(evidence_id: str, request: Request, response: Response) -> EvidenceDTO:
    """Return the exact quote and its place, checked against the stored document."""
    actor = resolve_actor(request)
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    found = open_reads().evidence.execute(actor, evidence_id)
    response.headers["Cache-Control"] = "private, no-store"
    return _to_dto(found)
