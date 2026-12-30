"""Read labeled cases by split. The held-out split has no way in (ADR-013)."""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import Name, Record, Sha256
from careevidence.evaluation.queries import QueryKind
from careevidence.ingestion.oracle import load_oracle

HELD_OUT = DatasetSplit.TEST
OPEN_SPLITS = tuple(split for split in DatasetSplit if split is not HELD_OUT)

type _Members = Annotated[tuple[Name, ...], Field(min_length=1)]


class SplitMembers(Record):
    """Who is in one split. It holds identifiers, never labels.

    ``queries`` lists the queries of each case that has any. ``query_kinds`` gives the wording
    and the channel of every one of them, or of none.
    """

    groups: _Members
    patients: _Members
    template_families: _Members
    cases: _Members
    oracle_sha256: Sha256
    queries: dict[Name, _Members] = Field(default_factory=dict)
    query_kinds: dict[Name, QueryKind] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.queries.keys() <= set(self.cases):
            raise ValueError("a query belongs to a case of another split")
        listed = {query_id for found in self.queries.values() for query_id in found}
        if self.query_kinds and self.query_kinds.keys() != listed:
            raise ValueError("the kinds name every query of the split, and no other")
        return self

    def planned_queries(self) -> dict[str, tuple[str, ...]]:
        """Give the queries of every case, as an ``EvaluationPlan`` of the whole split needs them.

        A case without queries is there with none. A split without queries gives nothing.
        """
        if not self.queries:
            return {}
        return {case_id: self.queries.get(case_id, ()) for case_id in self.cases}


class SealedMembers(Record):
    """What is public about a private test split: opaque IDs, and a commitment to each file.

    The commitment is an HMAC-SHA-256 with a private key, because the plain hash of a short
    label can be guessed.
    """

    groups: _Members
    patients: _Members
    cases: _Members
    commitments_hmac_sha256: Annotated[dict[Name, Sha256], Field(min_length=1)]


@dataclass(frozen=True, slots=True)
class HeldOutIdentifiers:
    """Every known identifier of the held-out split. All are empty before it exists."""

    cases: tuple[str, ...] = ()
    patients: tuple[str, ...] = ()
    groups: tuple[str, ...] = ()


class SplitManifest(Record):
    """Split membership written by the dataset build.

    Version 1 lists the four splits, each with the hash of its labels. Version 2 lists the open
    splits that the dataset already has, at least one. There the test split is absent, or sealed
    once it exists, and cases can have queries.
    """

    schema_version: Literal[1, 2]
    corpus_sha256: Sha256
    policies_sha256: Sha256
    grouped_by: tuple[Name, ...]
    near_duplicate_threshold: float
    max_cross_split_similarity: float
    splits: dict[DatasetSplit, SplitMembers]
    sealed: SealedMembers | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        members = tuple(self.splits.values())
        if self.schema_version == 1:
            if set(self.splits) != set(DatasetSplit):
                raise ValueError("every split must be listed")
            if self.sealed is not None or any(m.queries for m in members):
                raise ValueError("queries and a sealed split need version 2")
        elif not self.splits or HELD_OUT in self.splits:
            raise ValueError("version 2 lists open splits only, and seals the test split")
        sealed = HeldOutIdentifiers() if self.sealed is None else self.held_out
        _require_disjoint([*(m.cases for m in members), sealed.cases])
        _require_disjoint([*(m.patients for m in members), sealed.patients])
        _require_disjoint([*(m.groups for m in members), sealed.groups])
        _require_disjoint([*(m.template_families for m in members), sealed.groups])
        _require_disjoint(ids for m in members for ids in m.queries.values())
        return self

    @property
    def open_splits(self) -> tuple[DatasetSplit, ...]:
        """Give the readable splits that this dataset has, in the order of ``OPEN_SPLITS``."""
        return tuple(split for split in OPEN_SPLITS if split in self.splits)

    @property
    def held_out(self) -> HeldOutIdentifiers:
        if self.sealed is not None:
            return HeldOutIdentifiers(self.sealed.cases, self.sealed.patients, self.sealed.groups)
        members = self.splits.get(HELD_OUT)
        if members is None:
            return HeldOutIdentifiers()
        groups = (*members.groups, *members.template_families)
        return HeldOutIdentifiers(members.cases, members.patients, groups)

    def split_of(self, case_id: str) -> DatasetSplit | None:
        if case_id in self.held_out.cases:
            return HELD_OUT
        return next((s for s, members in self.splits.items() if case_id in members.cases), None)

    def has_query(self, case_id: str, query_id: str) -> bool:
        return any(query_id in m.queries.get(case_id, ()) for m in self.splits.values())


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
    for split in splits:
        if split not in manifest.splits:
            raise ValidationError(f"The dataset does not have the {split} split.")
    contents = {
        split: _verified_content(dataset_directory, split, manifest.splits[split])
        for split in splits
    }
    cases = _parse(contents)
    for split in contents:
        found = {case.case_id for case in cases if case.split is split}
        if found != set(manifest.splits[split].cases):
            raise ValidationError(f"The {split} oracle holds other cases than its manifest.")
    if manifest.schema_version != 1 and any(case.must_abstain is None for case in cases):
        raise ValidationError("A case does not say must_abstain, so its label could be wrong.")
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
