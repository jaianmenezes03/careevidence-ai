"""Docling behind the sandbox. The library itself is never imported here (ADR-025)."""

from __future__ import annotations

from collections.abc import Sequence

from careevidence.adapters.parsing.output import parse_output
from careevidence.domain.documents import ParsedDocument
from careevidence.domain.errors import QuarantineError, QuarantineReason
from careevidence.ingestion.intake import PDF_MEDIA_TYPE
from careevidence.ingestion.sandbox import SandboxLimits, run_sandboxed

DEFAULT_LIMITS = SandboxLimits(timeout_seconds=300, max_output_bytes=20 * 1024 * 1024)


class DoclingParser:
    """Send the PDF to a command that answers with our JSON contract."""

    def __init__(self, command: Sequence[str], limits: SandboxLimits = DEFAULT_LIMITS) -> None:
        self._command = tuple(command)
        self._limits = limits

    def parse(self, content: bytes, media_type: str) -> ParsedDocument:
        if media_type != PDF_MEDIA_TYPE:
            raise QuarantineError(QuarantineReason.UNSUPPORTED_TYPE)
        return parse_output(run_sandboxed(self._command, content, self._limits))
