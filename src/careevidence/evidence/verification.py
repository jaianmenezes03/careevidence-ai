"""Check a stored citation again before anyone reads it."""

from __future__ import annotations

from careevidence.domain.documents import DocumentVersion, ParsedDocument
from careevidence.domain.errors import UpstreamDataError
from careevidence.domain.evidence import EvidenceRef, PageLocator
from careevidence.evidence.locator import resolves


def require_verified(
    evidence: EvidenceRef, version: DocumentVersion, parsed: ParsedDocument
) -> PageLocator:
    """Return the locator when owner, version, hash, place and quote all match the document."""
    cited = (
        evidence.tenant_id,
        evidence.patient_id,
        evidence.source_id,
        evidence.source_version,
        evidence.source_sha256,
    )
    stored = (
        version.tenant_id,
        version.patient_id,
        version.document_id,
        version.version_id,
        version.content_sha256,
    )
    locator = evidence.locator
    if cited != stored or not isinstance(locator, PageLocator) or not resolves(parsed, locator):
        raise UpstreamDataError("The stored citation does not match its source.")
    return locator
