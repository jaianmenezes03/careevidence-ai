"""Document worker process. Start it with ``python -m careevidence.workers.documents``.

It runs the activities of ``DocumentIngestionWorkflow``. ``CAREEVIDENCE_DATABASE_URL`` must hold
the application login, and the object store and the parser image must be configured.
"""

from __future__ import annotations

import asyncio
import sys
from functools import partial

from temporalio.client import Client
from temporalio.worker import Worker

from careevidence.adapters.config import Settings
from careevidence.adapters.documents import open_document_repository
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import open_s3_object_store
from careevidence.adapters.parsing import open_docling_parser
from careevidence.domain.errors import CareEvidenceError
from careevidence.ingestion.fixture_documents import fixture_intake
from careevidence.telemetry.logging import configure_logging, get_logger, route_temporal_logs
from careevidence.workers.activities import DocumentIngestionActivities
from careevidence.workers.temporal import GRACEFUL_SHUTDOWN, serve
from careevidence.workflows.document_ingestion import DOCUMENT_QUEUE

# A parser may use 4 GB of memory and 4 processors. More documents at once need more workers.
MAX_DOCUMENTS = 1


def build_document_worker(client: Client, activities: DocumentIngestionActivities) -> Worker:
    return Worker(
        client,
        task_queue=DOCUMENT_QUEUE,
        activities=[activities.parse_document, activities.chunk_document],
        max_concurrent_activities=MAX_DOCUMENTS,
        graceful_shutdown_timeout=GRACEFUL_SHUTDOWN,
    )


def open_activities(settings: Settings) -> DocumentIngestionActivities:
    open_docling_parser(settings)  # A missing image stops the worker now, not at a document.
    return DocumentIngestionActivities(
        open_document_repository(settings.database_url, SystemClock()),
        open_s3_object_store(settings),
        fixture_intake(),
        partial(open_docling_parser, settings),
    )


async def run_document_worker(settings: Settings, activities: DocumentIngestionActivities) -> int:
    return await serve(settings, lambda client: build_document_worker(client, activities))


def main() -> None:
    settings = Settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    route_temporal_logs()
    try:
        activities = open_activities(settings)
    except (CareEvidenceError, RuntimeError) as error:
        get_logger("careevidence.workers").error(
            "document_worker_cannot_start", error_type=type(error).__name__
        )
        sys.exit(1)
    sys.exit(asyncio.run(run_document_worker(settings, activities)))


if __name__ == "__main__":
    main()
