"""Docling behind the sandbox. The library itself is never imported here (ADR-025)."""

from __future__ import annotations

from collections.abc import Callable

from careevidence.adapters.parsing.output import parse_output
from careevidence.domain.documents import ParsedDocument
from careevidence.domain.errors import QuarantineError, QuarantineReason
from careevidence.ingestion.intake import PDF_MEDIA_TYPE


class DoclingParser:
    """Send the PDF to a runner that answers with our JSON contract."""

    def __init__(self, run: Callable[[bytes], bytes]) -> None:
        self._run = run

    def parse(self, content: bytes, media_type: str) -> ParsedDocument:
        if media_type != PDF_MEDIA_TYPE:
            raise QuarantineError(QuarantineReason.UNSUPPORTED_TYPE)
        return parse_output(self._run(content))
