"""Source registry and hashed manifest covering every file of the dataset."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.errors import ValidationError

FHIR_VERSION = "4.0.1"
MANIFEST_NAME = "manifest.json"
_DATASET_ID = "careevidence-h1-synthetic"


class SourceStatus(StrEnum):
    APPROVED = "approved"
    NOT_INGESTED = "not_ingested"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(_StrictModel):
    """Origin and rights of a set of dataset files."""

    source_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    uri: str = Field(pattern=r"^https://")
    license: str = Field(min_length=1)
    version: str = Field(min_length=1)
    retrieved_on: date | None
    status: SourceStatus
    restrictions: str = Field(min_length=1)
    paths: tuple[str, ...]
    notice: str | None = None

    def owns(self, path: str) -> bool:
        """Match an exact file, or anything below a path that ends with a slash."""
        return any(path == p or (p.endswith("/") and path.startswith(p)) for p in self.paths)


class _SourceFile(_StrictModel):
    schema_version: Literal[1]
    sources: tuple[Source, ...]


def load_sources(data_directory: Path) -> tuple[Source, ...]:
    """Load the source registry; only approved sources may own files."""
    try:
        text = (data_directory / "sources.json").read_text(encoding="utf-8")
        sources = _SourceFile.model_validate_json(text).sources
    except PydanticValidationError as exc:
        raise ValidationError("Invalid source registry.") from exc
    for source in sources:
        if source.paths and source.status is not SourceStatus.APPROVED:
            raise ValidationError(f"Source {source.source_id} is not approved to own files.")
    return sources


def _owner(path: str, sources: tuple[Source, ...]) -> Source:
    owners = [s for s in sources if s.owns(path)]
    if len(owners) != 1:
        raise ValidationError(f"File {path} must belong to exactly one registered source.")
    return owners[0]


def render_manifest(data_directory: Path, generated: Mapping[str, bytes]) -> bytes:
    """Hash every dataset file, taking not-yet-written content from ``generated``."""
    sources = load_sources(data_directory)
    contents = {
        p.relative_to(data_directory).as_posix(): p.read_bytes()
        for p in data_directory.rglob("*")
        if p.is_file()
    }
    contents |= generated
    contents.pop(MANIFEST_NAME, None)
    files = [
        {
            "path": path,
            "sha256": hashlib.sha256(content).hexdigest(),
            "bytes": len(content),
            "source": _owner(path, sources).source_id,
        }
        for path, content in sorted(contents.items())
    ]
    manifest = {
        "schema_version": 1,
        "dataset": _DATASET_ID,
        "fhir_version": FHIR_VERSION,
        "sources": [s.model_dump(mode="json", exclude={"paths"}) for s in sources],
        "files": files,
    }
    return (json.dumps(manifest, indent=1) + "\n").encode("utf-8")


def _file_entries(manifest: dict[str, Any]) -> dict[str, Any]:
    return {entry["path"]: entry for entry in manifest["files"]}


def check_manifest(data_directory: Path) -> int:
    """Verify the manifest against the files on disk and return the number of files."""
    try:
        recorded = json.loads((data_directory / MANIFEST_NAME).read_text(encoding="utf-8"))
        if recorded["fhir_version"] != FHIR_VERSION:
            raise ValidationError(f"Unsupported FHIR version: {recorded['fhir_version']}.")
        actual = json.loads(render_manifest(data_directory, {}))
        before, after = _file_entries(recorded), _file_entries(actual)
    except (KeyError, TypeError, ValueError, FileNotFoundError) as exc:
        raise ValidationError("Dataset manifest is missing or malformed.") from exc
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    if changed:
        raise ValidationError(f"Files differ from the manifest: {', '.join(changed)}")
    if recorded != actual:
        raise ValidationError("Manifest metadata differs from the source registry.")
    return len(after)
