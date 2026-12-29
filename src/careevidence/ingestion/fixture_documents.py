"""Read the H2 PDFs of one patient as a document source.

The dates come from the FHIR corpus, never from the truth files, which hold labels.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path

from careevidence.domain.documents import DocumentVersion
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import to_fhir_id
from careevidence.ingestion.corpus import (
    CorpusBundle,
    laboratory_document_id,
    laboratory_panels,
    recorded_at,
)
from careevidence.ingestion.intake import PDF_MEDIA_TYPE, IntakePolicy, PdfIntake

FIXTURE_SOURCE = "h2_fixture"

# Rendition 1 is the original. The others are scans of the same version, kept to measure the
# parser, and a version has only one original.
_ORIGINAL = re.compile(r"(?P<document>\w+)\.v(?P<version>[1-9]\d*)\.r1\.pdf")


def fixture_intake() -> PdfIntake:
    """Accept files of this source, and of no other."""
    return PdfIntake(FIXTURE_SOURCE, IntakePolicy(frozenset({FIXTURE_SOURCE})))


def read_patient_documents(
    documents_directory: Path, bundle: CorpusBundle
) -> tuple[tuple[DocumentVersion, bytes], ...]:
    """Return every original of the patient, each version after the one it supersedes."""
    if bundle.patient_id is None:
        raise ValidationError("Shared resources have no patient documents.")
    folder = documents_directory / bundle.tenant_id / bundle.patient_id
    found = sorted((*_parse_name(path.name), path) for path in folder.glob("*.r1.pdf"))
    documents: list[tuple[DocumentVersion, bytes]] = []
    for document_id, number, path in found:
        content = path.read_bytes()
        recorded, effective = _dates(bundle, document_id, number)
        same = [version for version, _ in documents if version.document_id == document_id]
        version = DocumentVersion(
            tenant_id=bundle.tenant_id,
            patient_id=bundle.patient_id,
            document_id=document_id,
            version_id=f"v{number}",
            content_sha256=hashlib.sha256(content).hexdigest(),
            media_type=PDF_MEDIA_TYPE,
            size_bytes=len(content),
            recorded_at=recorded,
            effective_at=effective,
            supersedes=same[-1].version_id if same else None,
        )
        documents.append((version, content))
    return tuple(documents)


def _parse_name(name: str) -> tuple[str, int]:
    match = _ORIGINAL.fullmatch(name)
    if match is None:
        raise ValidationError("Unexpected document file name.")
    return match["document"], int(match["version"])


def _dates(bundle: CorpusBundle, document_id: str, number: int) -> tuple[datetime, datetime | None]:
    """Return when the version became known and the date it carries."""
    if document_id == laboratory_document_id(bundle):
        # The table collects many results, so it is known only when the last one is.
        panels, results = laboratory_panels(bundle)
        return max(recorded_at(resource) for resource in (*panels, *results)), None
    for resource in bundle.resources:
        if (resource["resourceType"], resource["id"], resource["meta"]["versionId"]) == (
            "DocumentReference",
            to_fhir_id(document_id),
            str(number),
        ):
            return recorded_at(resource), datetime.fromisoformat(resource["date"])
    raise ValidationError("A document is not in the corpus.")
