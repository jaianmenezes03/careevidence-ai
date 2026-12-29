"""The document worker with a parser that a test controls through files in a folder.

Start it with ``python -m tests.integration.scripted_document_worker FOLDER``. PostgreSQL, the
object store, the inspection and the chunking are the real ones. The parser answers with a
recording of the real one.

- ``hold``: the parser waits while this file exists.
- ``crash_after``: names a write. The process dies right after that write is committed.
- ``parser.log``: what the parser did, one word for each line.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
from pathlib import Path
from typing import Any

from careevidence.adapters.config import Settings
from careevidence.adapters.documents import open_document_repository
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import open_s3_object_store
from careevidence.adapters.parsing import RecordedParser
from careevidence.domain.documents import ParsedDocument
from careevidence.domain.errors import ProcessingStoppedError
from careevidence.ingestion.fixture_documents import fixture_intake
from careevidence.telemetry.logging import configure_logging, route_temporal_logs
from careevidence.workers.activities import DocumentIngestionActivities
from careevidence.workers.documents import run_document_worker

RECORDINGS = Path("tests/fixtures/parser")


class ScriptedParser:
    def __init__(self, folder: Path, stop: threading.Event) -> None:
        self._folder, self._stop = folder, stop

    def parse(self, content: bytes, media_type: str) -> ParsedDocument:
        self._log("started")
        while (self._folder / "hold").exists():
            if self._stop.wait(0.05):
                self._log("stopped")
                raise ProcessingStoppedError
        return RecordedParser.from_directory(RECORDINGS).parse(content, media_type)

    def _log(self, word: str) -> None:
        with (self._folder / "parser.log").open("a", encoding="utf-8") as log:
            log.write(f"{word}\n")


class DyingRepository:
    """Forwards every call. After the chosen write, the process ends with no goodbye."""

    def __init__(self, repository: object, folder: Path) -> None:
        self._repository, self._order = repository, folder / "crash_after"

    def __getattr__(self, name: str) -> Any:
        call = getattr(self._repository, name)
        if not self._order.exists() or self._order.read_text("utf-8") != name:
            return call

        def die(*arguments: Any) -> None:
            call(*arguments)
            self._order.unlink()
            os._exit(1)

        return die


def main() -> None:
    folder = Path(sys.argv[1])
    settings = Settings()
    configure_logging()
    route_temporal_logs()
    repository: Any = DyingRepository(
        open_document_repository(settings.database_url, SystemClock()), folder
    )
    activities = DocumentIngestionActivities(
        repository,
        open_s3_object_store(settings),
        fixture_intake(),
        lambda stop: ScriptedParser(folder, stop),
    )
    sys.exit(asyncio.run(run_document_worker(settings, activities)))


if __name__ == "__main__":
    main()
