"""Decide whether a document may go to the parser."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from dataclasses import dataclass, replace

from careevidence.domain.documents import DocumentVersion, ParsedDocument
from careevidence.domain.errors import QuarantineError, QuarantineReason
from careevidence.domain.validation import require
from careevidence.ingestion.coverage import text_coverage
from careevidence.ingestion.sandbox import SandboxLimits, run_sandboxed

PDF_MEDIA_TYPE = "application/pdf"
MAX_TEXT_BYTES = 20 * 1024 * 1024
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
INSPECTION_LIMITS = SandboxLimits(
    timeout_seconds=30, max_output_bytes=1024, max_memory_bytes=1024 * 1024 * 1024
)

_PDF_SIGNATURE = b"%PDF-"
_ARCHIVE_SIGNATURES = (
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"\x1f\x8b",
    b"7z\xbc\xaf",
    b"Rar!",
    b"BZh",
    b"\xfd7zXZ",
)
_TEXT_COMMAND = (sys.executable, "-I", "-m", "careevidence.ingestion.text_layer")
_INSPECTION_COMMAND = (sys.executable, "-I", "-m", "careevidence.ingestion.pdf_inspection")


@dataclass(frozen=True, slots=True)
class IntakePolicy:
    """Sources are the server's own names for where documents come from. None is implied."""

    approved_sources: frozenset[str]
    max_bytes: int = MAX_DOCUMENT_BYTES
    inspection_limits: SandboxLimits = INSPECTION_LIMITS

    def __post_init__(self) -> None:
        require(self.max_bytes > 0, "The size limit must be positive.")


def check_intake(
    content: bytes, version: DocumentVersion, source: str, policy: IntakePolicy
) -> int:
    """Return the number of pages of an acceptable PDF, or raise ``QuarantineError``.

    The cheap checks come first. The file is opened only in a child process.
    """
    check_received(content, version, source, policy)
    _check_type(content, version.media_type)
    return _page_count(run_sandboxed(_INSPECTION_COMMAND, content, policy.inspection_limits))


def check_received(
    content: bytes, version: DocumentVersion, source: str, policy: IntakePolicy
) -> None:
    """Refuse what must not even be stored. The content is only counted and hashed."""
    if source not in policy.approved_sources:
        raise QuarantineError(QuarantineReason.UNAPPROVED_SOURCE)
    if len(content) > policy.max_bytes:
        raise QuarantineError(QuarantineReason.TOO_LARGE)
    if (
        len(content) != version.size_bytes
        or hashlib.sha256(content).hexdigest() != version.content_sha256
    ):
        raise QuarantineError(QuarantineReason.CONTENT_MISMATCH)


@dataclass(frozen=True, slots=True)
class PdfIntake:
    """Implements ``DocumentIntakePort`` for the files of one source."""

    source: str
    policy: IntakePolicy

    def check_received(self, content: bytes, version: DocumentVersion) -> None:
        check_received(content, version, self.source, self.policy)

    def inspect(self, content: bytes, version: DocumentVersion) -> int:
        return check_intake(content, version, self.source, self.policy)

    def text_coverage(self, content: bytes, parsed: ParsedDocument) -> float:
        limits = replace(self.policy.inspection_limits, max_output_bytes=MAX_TEXT_BYTES)
        declared = json.loads(run_sandboxed(_TEXT_COMMAND, content, limits))
        return text_coverage(declared, parsed)


def _check_type(content: bytes, media_type: str) -> None:
    # The second test also finds a ZIP appended to a real PDF.
    if content.startswith(_ARCHIVE_SIGNATURES) or zipfile.is_zipfile(io.BytesIO(content)):
        raise QuarantineError(QuarantineReason.ARCHIVE)
    if media_type != PDF_MEDIA_TYPE or not content.startswith(_PDF_SIGNATURE):
        raise QuarantineError(QuarantineReason.UNSUPPORTED_TYPE)


def _page_count(output: bytes) -> int:
    """Read the verdict. Anything unexpected counts as a crash, never as approval."""
    try:
        verdict = json.loads(output)
        if "reason" in verdict:
            reason = QuarantineReason(verdict["reason"])
        elif type(count := verdict["page_count"]) is int and count > 0:
            return count
        else:
            reason = QuarantineReason.PARSER_CRASHED
    except (ValueError, KeyError, TypeError):
        reason = QuarantineReason.PARSER_CRASHED
    raise QuarantineError(reason)
