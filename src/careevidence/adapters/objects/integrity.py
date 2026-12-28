"""Content checks shared by every object store.

Garage has no bucket versioning or object lock, and it accepts ``If-None-Match`` without
applying it. Immutability therefore rests on two rules: the key contains the content hash,
and no byte is written or returned before it matches that hash. Two writers of the same key
can only write the same content.
"""

from __future__ import annotations

import hashlib

from careevidence.domain.documents import DocumentVersion
from careevidence.domain.errors import UpstreamDataError, ValidationError


def _matches(version: DocumentVersion, content: bytes) -> bool:
    return (
        len(content) == version.size_bytes
        and hashlib.sha256(content).hexdigest() == version.content_sha256
    )


def require_declared_content(version: DocumentVersion, content: bytes) -> None:
    """Refuse to store bytes that are not the ones the version describes."""
    if not _matches(version, content):
        raise ValidationError("Document content does not match its recorded hash.")


def verified_content(version: DocumentVersion, content: bytes) -> bytes:
    """Return stored bytes only when they are still the original ones."""
    if not _matches(version, content):
        raise UpstreamDataError("The stored document does not match its recorded hash.")
    return content
