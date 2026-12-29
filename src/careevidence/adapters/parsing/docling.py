"""Docling behind the sandbox. The library itself is never imported here (ADR-025)."""

from __future__ import annotations

import threading
from collections.abc import Callable

from careevidence.adapters.config import Settings
from careevidence.adapters.parsing.container import ParserContainer
from careevidence.adapters.parsing.output import parse_output
from careevidence.domain.documents import ParsedDocument
from careevidence.domain.errors import QuarantineError, QuarantineReason, ValidationError
from careevidence.ingestion.intake import PDF_MEDIA_TYPE


class DoclingParser:
    """Send the PDF to a runner that answers with our JSON contract."""

    def __init__(self, run: Callable[[bytes], bytes]) -> None:
        self._run = run

    def parse(self, content: bytes, media_type: str) -> ParsedDocument:
        if media_type != PDF_MEDIA_TYPE:
            raise QuarantineError(QuarantineReason.UNSUPPORTED_TYPE)
        return parse_output(self._run(content))


def open_docling_parser(settings: Settings, stop: threading.Event | None = None) -> DoclingParser:
    """Use the parser image of the settings. Setting ``stop`` ends a document half way."""
    if settings.parser_image is None:
        raise ValidationError("Set CAREEVIDENCE_PARSER_IMAGE to the hash of the parser image.")
    container = ParserContainer(settings.parser_image, settings.parser_models, stop=stop)
    return DoclingParser(container.run)
