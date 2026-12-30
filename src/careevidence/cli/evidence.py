"""Draw one stored citation on the image of its page."""

from __future__ import annotations

from pathlib import Path

from careevidence.adapters.audit import SqlAuditLog
from careevidence.adapters.config import Settings
from careevidence.adapters.documents import SqlDocumentRepository, open_document_engine
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import open_s3_object_store
from careevidence.application.audit import AuditedReader
from careevidence.application.evidence import ReadDocumentUseCase, ReadEvidenceUseCase
from careevidence.domain.entities import ActorContext, Role
from careevidence.evidence.page_image import draw_citation

_ACTOR = "cli_draw_evidence"


def draw_stored_evidence(
    settings: Settings, tenant_id: str, patient_id: str, evidence_id: str, output: Path
) -> int:
    """Write the image and return the page number. Both reads are checked and audited."""
    clock = SystemClock()
    objects = open_s3_object_store(settings)
    engine = open_document_engine(settings.database_url)
    try:
        repository = SqlDocumentRepository(engine, clock)
        reader = AuditedReader(SqlAuditLog(engine), clock)
        actor = ActorContext(_ACTOR, tenant_id, frozenset({Role.REVIEWER}), frozenset({patient_id}))
        found = ReadEvidenceUseCase(repository, reader).execute(actor, evidence_id)
        original = ReadDocumentUseCase(repository, objects, reader).execute(
            actor, found.version.document_id, found.version.version_id
        )
    finally:
        engine.dispose()
    image = draw_citation(original.content, found.locator)
    with output.open("xb") as stream:
        stream.write(image)
    return found.locator.page
