"""The ingestion steps of T10 as Temporal activities (H2 T20)."""

from __future__ import annotations

import threading
from collections.abc import Callable

from temporalio import activity

from careevidence.application.ingestion import IngestDocumentUseCase, StepResult
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ingestion_runs import IngestionRequest
from careevidence.domain.ports import (
    DocumentIntakePort,
    DocumentParserPort,
    DocumentRepository,
    ObjectStorePort,
)
from careevidence.ingestion.chunking import split_document
from careevidence.workers.activities.execution import run_blocking
from careevidence.workflows.document_ingestion import (
    CHUNK_DOCUMENT,
    PARSE_DOCUMENT,
    IngestionOutcome,
)

_ACTOR = "worker_document_ingestion"

type ParserFactory = Callable[[threading.Event], DocumentParserPort]
type Step = Callable[[IngestDocumentUseCase, FhirScope, str, str], StepResult]


class DocumentIngestionActivities:
    """Every activity works for the one patient of its request, and finds nothing else.

    ``open_parser`` receives the event that stops the parser when the activity is cancelled.
    """

    def __init__(
        self,
        repository: DocumentRepository,
        objects: ObjectStorePort,
        intake: DocumentIntakePort,
        open_parser: ParserFactory,
    ) -> None:
        self._repository = repository
        self._objects = objects
        self._intake = intake
        self._open_parser = open_parser

    @activity.defn(name=PARSE_DOCUMENT)
    async def parse_document(self, request: IngestionRequest) -> IngestionOutcome:
        return await self._run(IngestDocumentUseCase.parse, request)

    @activity.defn(name=CHUNK_DOCUMENT)
    async def chunk_document(self, request: IngestionRequest) -> IngestionOutcome:
        return await self._run(IngestDocumentUseCase.chunk, request)

    async def _run(self, step: Step, request: IngestionRequest) -> IngestionOutcome:
        def work(stop: threading.Event) -> StepResult:
            scope = FhirScope(_ACTOR, request.tenant_id, request.patient_id)
            key = (request.document_id, request.version_id)
            if self._repository.get_version(scope, *key).content_sha256 != request.content_sha256:
                raise NotFoundError
            return step(self._use_case(stop), scope, *key)

        result = await run_blocking(work)
        return IngestionOutcome(result.state, result.reason)

    def _use_case(self, stop: threading.Event) -> IngestDocumentUseCase:
        return IngestDocumentUseCase(
            self._repository, self._objects, self._intake, self._open_parser(stop), split_document
        )
