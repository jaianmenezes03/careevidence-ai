"""Read labeled cases by split. The held-out split has no way in (ADR-013)."""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import Name, Record, Sha256
from careevidence.ingestion.oracle import load_oracle

HELD_OUT = DatasetSplit.TEST
OPEN_SPLITS = tuple(split for split in DatasetSplit if split is not HELD_OUT)

type _Members = Annotated[tuple[Name, ...], Field(min_length=1)]


class SplitMembers(Record):
    """Who is in one split. It holds identifiers, never labels."""

    groups: _Members
    patients: _Members
    template_families: _Members
    cases: _Members
    oracle_sha256: Sha256


class SplitManifest(Record):
    """Split membership written by the dataset build."""

    schema_version: Literal[1]
    corpus_sha256: Sha256
    policies_sha256: Sha256
    grouped_by: tuple[Name, ...]
    near_duplicate_threshold: float
    max_cross_split_similarity: float
    splits: dict[DatasetSplit, SplitMembers]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if set(self.splits) != set(DatasetSplit):
            raise ValueError("every split must be listed")
        members = self.splits.values()
        _require_disjoint(m.cases for m in members)
        _require_disjoint(m.patients for m in members)
        _require_disjoint(m.groups for m in members)
        _require_disjoint(m.template_families for m in members)
        return self

    @property
    def held_out(self) -> SplitMembers:
        return self.splits[HELD_OUT]

    def split_of(self, case_id: str) -> DatasetSplit | None:
        return next((s for s, members in self.splits.items() if case_id in members.cases), None)


def _require_disjoint(collections: Iterable[tuple[str, ...]]) -> None:
    values = [value for collection in collections for value in collection]
    if len(values) != len(set(values)):
        raise ValueError("a member is listed twice")


def load_split_manifest(dataset_directory: Path) -> SplitManifest:
    try:
        content = (dataset_directory / "manifests" / "splits.json").read_bytes()
        return SplitManifest.model_validate_json(content)
    except (OSError, PydanticValidationError) as exc:
        raise ValidationError("The split manifest is missing or invalid.") from exc


def load_cases(dataset_directory: Path, splits: Collection[DatasetSplit]) -> tuple[OracleCase, ...]:
    """Read the named splits, each checked against the manifest, ordered by case ID."""
    if HELD_OUT in splits:
        raise ValidationError("The test split is held out and cannot be read for evaluation.")
    if not splits:
        raise ValidationError("Name at least one split.")
    manifest = load_split_manifest(dataset_directory)
    contents = {
        split: _verified_content(dataset_directory, split, manifest.splits[split])
        for split in splits
    }
    cases = _parse(contents)
    for split in contents:
        found = {case.case_id for case in cases if case.split is split}
        if found != set(manifest.splits[split].cases):
            raise ValidationError(f"The {split} oracle holds other cases than its manifest.")
    return cases


def _verified_content(directory: Path, split: DatasetSplit, members: SplitMembers) -> bytes:
    try:
        content = (directory / "oracle" / f"{split}.jsonl").read_bytes()
    except OSError as exc:
        raise ValidationError(f"The {split} oracle cannot be read.") from exc
    if hashlib.sha256(content).hexdigest() != members.oracle_sha256:
        raise ValidationError(f"The {split} oracle does not match its manifest.")
    return content


def _parse(contents: dict[DatasetSplit, bytes]) -> tuple[OracleCase, ...]:
    """Parse the verified bytes.

    ``load_oracle`` reads every file of a directory, so it gets one that holds only these.
    """
    with tempfile.TemporaryDirectory(prefix="careevidence-oracle-") as directory:
        for split, content in contents.items():
            (Path(directory) / f"{split}.jsonl").write_bytes(content)
        return load_oracle(Path(directory))
