"""Check a stored citation again before anyone reads it."""

from __future__ import annotations

from careevidence.domain.documents import DocumentVersion, ParsedDocument
from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.evidence import (
    CitedSource,
    EvidenceRef,
    FhirLocator,
    PageLocator,
    PolicyLocator,
)
from careevidence.domain.fhir import from_fhir_id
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


def require_same_source(
    evidence: EvidenceRef, locator: FhirLocator | PolicyLocator, source: CitedSource
) -> CitedSource:
    """Return the source when it is the one that was cited, with the same content."""
    if isinstance(locator, FhirLocator):
        reference = locator.reference
        try:
            named = (from_fhir_id(reference.resource_id), reference.version)
        except ValidationError as exc:
            raise UpstreamDataError from exc
    else:
        named = (locator.policy_id, locator.revision)
    if (evidence.source_id, evidence.source_version, evidence.source_sha256) != (
        *named,
        source.sha256,
    ):
        raise UpstreamDataError("The stored citation does not match its source.")
    return source
