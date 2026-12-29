"""Decide whether a document may go to the parser."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from dataclasses import dataclass

from careevidence.domain.documents import DocumentVersion
from careevidence.domain.errors import QuarantineError, QuarantineReason
from careevidence.domain.validation import require
from careevidence.ingestion.sandbox import SandboxLimits, run_sandboxed

PDF_MEDIA_TYPE = "application/pdf"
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
    if source not in policy.approved_sources:
        raise QuarantineError(QuarantineReason.UNAPPROVED_SOURCE)
    if len(content) > policy.max_bytes:
        raise QuarantineError(QuarantineReason.TOO_LARGE)
    if (
        len(content) != version.size_bytes
        or hashlib.sha256(content).hexdigest() != version.content_sha256
    ):
        raise QuarantineError(QuarantineReason.CONTENT_MISMATCH)
    _check_type(content, version.media_type)
    return _page_count(run_sandboxed(_INSPECTION_COMMAND, content, policy.inspection_limits))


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
