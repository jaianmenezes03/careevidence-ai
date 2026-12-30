"""Reads of one document: its original, its versions and their differences."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel

from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.problems import problem_responses
from careevidence.api.run_scope import InRun
from careevidence.domain.documents import DocumentVersion
from careevidence.evidence.comparison import Passage

router = APIRouter(prefix="/v1/documents", tags=["documents"])

_PDF = "application/pdf"
# The browser must neither keep the file, nor guess another type, nor run anything inside it.
_SAFE_HEADERS = {
    "Cache-Control": "private, no-store",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
_CONTENT: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "The original file.",
        "content": {_PDF: {"schema": {"type": "string", "format": "binary"}}},
    }
}


class DocumentVersionDTO(BaseModel):
    version_id: str
    content_sha256: str
    media_type: str
    size_bytes: int
    recorded_at: datetime
    effective_at: datetime | None
    supersedes: str | None


class DocumentVersionsDTO(BaseModel):
    """The readable versions, oldest first.

    ``in_force`` is null when the document was withdrawn, or when its version in force cannot be
    read. No older version takes its place.
    """

    document_id: str
    versions: list[DocumentVersionDTO]
    in_force: str | None
    withdrawn_at: datetime | None


class PassageDTO(BaseModel):
    """One text block, or one table row with its cells joined by a bar. ``box`` is 0 to 1."""

    page: int
    box: tuple[float, float, float, float]
    text: str


class ChangeDTO(BaseModel):
    """An empty side means added or removed. The passages of the two sides are not paired."""

    before: list[PassageDTO]
    after: list[PassageDTO]


class VersionComparisonDTO(BaseModel):
    """Differences of text only. It does not say which version is right.

    When ``same_parser`` is false, a difference can come from the reading of the file.
    """

    document_id: str
    before: DocumentVersionDTO
    after: DocumentVersionDTO
    same_parser: bool
    unchanged: int
    changes: list[ChangeDTO]


def _to_version_dto(version: DocumentVersion) -> DocumentVersionDTO:
    return DocumentVersionDTO(
        version_id=version.version_id,
        content_sha256=version.content_sha256,
        media_type=version.media_type,
        size_bytes=version.size_bytes,
        recorded_at=version.recorded_at,
        effective_at=version.effective_at,
        supersedes=version.supersedes,
    )


def _to_passages(passages: tuple[Passage, ...]) -> list[PassageDTO]:
    return [PassageDTO(page=p.page, box=p.box.as_tuple(), text=p.text) for p in passages]


@router.get(
    "/{document_id}/versions",
    response_model=DocumentVersionsDTO,
    responses=problem_responses(401, 404, 502),
)
def list_document_versions(
    document_id: str, request: Request, response: Response, scope: InRun
) -> DocumentVersionsDTO:
    """List the versions of one document."""
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    found = open_reads().versions.execute(scope.actor, document_id, run_id=scope.run_id)
    response.headers["Cache-Control"] = "private, no-store"
    return DocumentVersionsDTO(
        document_id=document_id,
        versions=[_to_version_dto(version) for version in found.versions],
        in_force=found.in_force,
        withdrawn_at=found.withdrawn_at,
    )


@router.get(
    "/{document_id}/comparison",
    response_model=VersionComparisonDTO,
    responses=problem_responses(400, 401, 404, 502),
)
def compare_document_versions(
    document_id: str,
    before: Annotated[str, Query(min_length=1, max_length=64)],
    after: Annotated[str, Query(min_length=1, max_length=64)],
    request: Request,
    response: Response,
    scope: InRun,
) -> VersionComparisonDTO:
    """Compare the text of two versions of one document. Too long a pair is an error."""
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    found = open_reads().comparison.execute(
        scope.actor, document_id, before, after, run_id=scope.run_id
    )
    response.headers["Cache-Control"] = "private, no-store"
    return VersionComparisonDTO(
        document_id=document_id,
        before=_to_version_dto(found.before),
        after=_to_version_dto(found.after),
        same_parser=found.same_parser,
        unchanged=found.result.unchanged,
        changes=[
            ChangeDTO(before=_to_passages(change.before), after=_to_passages(change.after))
            for change in found.result.changes
        ],
    )


@router.get(
    "/{document_id}/versions/{version_id}/content",
    response_class=Response,
    responses=_CONTENT | problem_responses(401, 404, 502),
)
def get_document_content(
    document_id: str, version_id: str, request: Request, scope: InRun
) -> Response:
    """Return the whole original of one document version. There is no public object URL."""
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    found = open_reads().document.execute(scope.actor, document_id, version_id, run_id=scope.run_id)
    is_pdf = found.version.media_type == _PDF
    name = f"{found.version.document_id}.{found.version.version_id}{'.pdf' if is_pdf else ''}"
    return Response(
        content=found.content,
        media_type=_PDF if is_pdf else "application/octet-stream",
        headers={**_SAFE_HEADERS, "Content-Disposition": f'attachment; filename="{name}"'},
    )
