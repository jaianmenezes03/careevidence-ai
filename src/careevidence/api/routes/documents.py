"""Original document read for the citation viewer."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.identity import resolve_actor
from careevidence.api.problems import problem_responses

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


@router.get(
    "/{document_id}/versions/{version_id}/content",
    response_class=Response,
    responses=_CONTENT | problem_responses(401, 404, 502),
)
def get_document_content(document_id: str, version_id: str, request: Request) -> Response:
    """Return the whole original of one document version. There is no public object URL."""
    actor = resolve_actor(request)
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    found = open_reads().document.execute(actor, document_id, version_id)
    is_pdf = found.version.media_type == _PDF
    name = f"{found.version.document_id}.{found.version.version_id}{'.pdf' if is_pdf else ''}"
    return Response(
        content=found.content,
        media_type=_PDF if is_pdf else "application/octet-stream",
        headers={**_SAFE_HEADERS, "Content-Disposition": f'attachment; filename="{name}"'},
    )
