"""Draw one stored citation on the image of its page."""

from __future__ import annotations

from pathlib import Path

from careevidence.adapters.audit import SqlAuditLog
from careevidence.adapters.citations import HapiCitations, RegistryCitations
from careevidence.adapters.config import Settings
from careevidence.adapters.documents import SqlDocumentRepository, open_document_engine
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import open_s3_object_store
from careevidence.application.audit import AuditedReader
from careevidence.application.evidence import ReadDocumentUseCase, ReadEvidenceUseCase
from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import ValidationError
from careevidence.domain.evidence import PageLocator
from careevidence.evidence.page_image import draw_citation
from careevidence.ingestion.policies import load_policy_registry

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
        records = HapiCitations(settings.fhir_base_url)
        policies = RegistryCitations(load_policy_registry(settings.policies))
        evidence = (
            ReadEvidenceUseCase(repository, records, policies, reader)
            .execute(actor, evidence_id)
            .evidence
        )
        locator = evidence.locator
        if not isinstance(locator, PageLocator):
            raise ValidationError("Only a citation of a page can be drawn.")
        original = ReadDocumentUseCase(repository, objects, reader).execute(
            actor, evidence.source_id, evidence.source_version
        )
    finally:
        engine.dispose()
    image = draw_citation(original.content, locator)
    with output.open("xb") as stream:
        stream.write(image)
    return locator.page
