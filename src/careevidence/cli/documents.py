"""Wire the ingestion of the H2 documents to PostgreSQL, the object store and the parser."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from careevidence.adapters.config import Settings
from careevidence.adapters.documents import open_document_repository
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import open_s3_object_store
from careevidence.adapters.parsing import DoclingParser, ParserContainer
from careevidence.application.ingestion import IngestDocumentUseCase
from careevidence.application.source_ingestion import IngestSourceUseCase, SourceIngestionResult
from careevidence.application.withdrawal import WithdrawMissingDocumentsUseCase
from careevidence.domain.errors import DeletionFuseError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.ingestion.chunking import split_document
from careevidence.ingestion.corpus import CorpusBundle, load_corpus
from careevidence.ingestion.fixture_documents import FIXTURE_SOURCE, read_patient_documents
from careevidence.ingestion.intake import IntakePolicy, PdfIntake
from careevidence.ingestion.validation import validate_dataset

_ACTOR = "cli_ingest_documents"


def ingest_fixture_documents(
    settings: Settings, data_directory: Path, patients: Collection[str]
) -> dict[str, Any]:
    """Ingest the documents of the given patients, or of all, and return a summary."""
    if validate_dataset(data_directory).issues:
        raise ValidationError("The dataset has issues; run validate-dataset.")
    fixtures = data_directory / "fixtures"
    bundles = _select(load_corpus(fixtures / "h1" / "fhir").bundles, patients)
    use_case = _build(settings)
    results: list[SourceIngestionResult] = []
    refused: list[str] = []
    for bundle in bundles:
        assert bundle.patient_id is not None
        scope = FhirScope(_ACTOR, bundle.tenant_id, bundle.patient_id)
        read_at = datetime.now(UTC)
        documents = read_patient_documents(fixtures / "h2" / "documents", bundle)
        try:
            results.append(use_case.execute(scope, documents, read_at))
        except DeletionFuseError:
            refused.append(bundle.patient_id)
    return _summary(results, refused)


def _select(
    bundles: tuple[CorpusBundle, ...], patients: Collection[str]
) -> tuple[CorpusBundle, ...]:
    if set(patients) - {bundle.patient_id for bundle in bundles}:
        raise ValidationError("A patient is not in the corpus.")
    return tuple(
        bundle
        for bundle in bundles
        if bundle.patient_id is not None and (not patients or bundle.patient_id in patients)
    )


def _build(settings: Settings) -> IngestSourceUseCase:
    if settings.parser_image is None:
        raise ValidationError("Set CAREEVIDENCE_PARSER_IMAGE to the hash of the parser image.")
    parser = DoclingParser(ParserContainer(settings.parser_image, settings.parser_models).run)
    objects = open_s3_object_store(settings)
    repository = open_document_repository(settings.database_url, SystemClock())
    intake = PdfIntake(FIXTURE_SOURCE, IntakePolicy(frozenset({FIXTURE_SOURCE})))
    return IngestSourceUseCase(
        IngestDocumentUseCase(repository, objects, intake, parser, split_document),
        WithdrawMissingDocumentsUseCase(repository),
    )


def _summary(results: list[SourceIngestionResult], refused: list[str]) -> dict[str, Any]:
    outcomes = [outcome for result in results for outcome in result.outcomes]
    return {
        "documents": dict(Counter(o.state.value if o.state else "REFUSED" for o in outcomes)),
        "attention": [
            {
                "document_id": outcome.document_id,
                "version_id": outcome.version_id,
                "state": outcome.state,
                "reason": outcome.reason,
                "coverage": outcome.coverage,
            }
            for outcome in outcomes
            if outcome.needs_attention
        ],
        "withdrawn": [document for result in results for document in result.withdrawn],
        "returned": [document for result in results for document in result.returned],
        "refused_listings": refused,
    }
