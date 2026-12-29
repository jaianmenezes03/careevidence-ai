"""Replay recorded parser output, so that tests need neither the container nor the models."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

from careevidence.adapters.parsing.output import parse_output
from careevidence.domain.documents import ParsedDocument
from careevidence.domain.errors import NotFoundError, QuarantineError, QuarantineReason
from careevidence.ingestion.intake import PDF_MEDIA_TYPE


class RecordedParser:
    """Answer only for the exact bytes that were recorded."""

    def __init__(self, outputs: Mapping[str, bytes]) -> None:
        self._outputs = dict(outputs)

    @classmethod
    def from_directory(cls, directory: Path) -> RecordedParser:
        records = [json.loads(p.read_text("utf-8")) for p in sorted(directory.glob("*.json"))]
        return cls({r["document_sha256"]: json.dumps(r["output"]).encode() for r in records})

    def parse(self, content: bytes, media_type: str) -> ParsedDocument:
        if media_type != PDF_MEDIA_TYPE:
            raise QuarantineError(QuarantineReason.UNSUPPORTED_TYPE)
        output = self._outputs.get(hashlib.sha256(content).hexdigest())
        if output is None:
            raise NotFoundError("No parser recording exists for this document.")
        return parse_output(output)
