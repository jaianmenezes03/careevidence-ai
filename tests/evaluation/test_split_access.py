"""Evaluation code reads only the splits it names, and never the held-out one."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.audit import audit_open_splits
from careevidence.evaluation.cases import OPEN_SPLITS, load_cases, load_split_manifest

DATASET = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "h1"


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    """Copy without test labels: the file is there, but reading it cannot work."""
    shutil.copytree(DATASET / "manifests", tmp_path / "manifests")
    (tmp_path / "oracle").mkdir()
    for split in OPEN_SPLITS:
        shutil.copy(DATASET / "oracle" / f"{split}.jsonl", tmp_path / "oracle")
    (tmp_path / "oracle" / "test.jsonl").write_bytes(b"\xff not an oracle file")
    return tmp_path


def _edit_manifest(dataset: Path, edit: Callable[[dict[str, Any]], object]) -> None:
    path = dataset / "manifests" / "splits.json"
    payload = json.loads(path.read_bytes())
    edit(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_every_open_split_is_readable_without_the_test_labels(dataset: Path) -> None:
    for split, size in zip(OPEN_SPLITS, (12, 4, 4), strict=True):
        cases = load_cases(dataset, [split])
        assert len(cases) == size
        assert {case.split for case in cases} == {split}
    assert len(load_cases(dataset, OPEN_SPLITS)) == 20
    shutil.copytree(DATASET / "fhir", dataset / "fhir")
    assert audit_open_splits(dataset).findings == ()


@pytest.mark.parametrize("splits", [[DatasetSplit.TEST], list(DatasetSplit)])
def test_held_out_split_is_refused_before_any_file_is_opened(
    tmp_path: Path, splits: list[DatasetSplit]
) -> None:
    with pytest.raises(ValidationError, match="held out"):
        load_cases(tmp_path / "missing", splits)


def test_splits_must_be_named(dataset: Path) -> None:
    with pytest.raises(ValidationError, match="at least one split"):
        load_cases(dataset, [])


def test_only_the_named_split_is_opened(dataset: Path) -> None:
    (dataset / "oracle" / "selection.jsonl").unlink()
    assert len(load_cases(dataset, [DatasetSplit.TRAIN])) == 12
    with pytest.raises(ValidationError, match="selection"):
        load_cases(dataset, [DatasetSplit.TRAIN, DatasetSplit.SELECTION])


def test_one_changed_byte_is_refused(dataset: Path) -> None:
    path = dataset / "oracle" / "train.jsonl"
    content = path.read_bytes()
    path.write_bytes(content.replace(b"MISSING", b"PRESENT", 1))
    with pytest.raises(ValidationError, match="does not match its manifest"):
        load_cases(dataset, [DatasetSplit.TRAIN])


def test_file_with_other_cases_is_refused_even_with_a_matching_hash(dataset: Path) -> None:
    shutil.copy(dataset / "oracle" / "selection.jsonl", dataset / "oracle" / "train.jsonl")

    def swap_hash(payload: dict[str, Any]) -> None:
        splits = payload["splits"]
        splits["train"]["oracle_sha256"] = splits["selection"]["oracle_sha256"]

    _edit_manifest(dataset, swap_hash)
    with pytest.raises(ValidationError, match="other cases"):
        load_cases(dataset, [DatasetSplit.TRAIN])


@pytest.mark.parametrize(
    "edit",
    [
        lambda p: p["splits"].pop("test"),
        lambda p: p.update(schema_version=2),
        lambda p: p["splits"]["train"].update(oracle_sha256="short"),
        lambda p: p["splits"]["test"].update(cases=[]),
        lambda p: p["splits"]["train"]["cases"].append(p["splits"]["test"]["cases"][0]),
        lambda p: p["splits"]["train"]["patients"].append(p["splits"]["test"]["patients"][0]),
        lambda p: p["splits"]["train"]["groups"].append(p["splits"]["test"]["groups"][0]),
    ],
)
def test_unusable_manifest_is_refused(
    dataset: Path, edit: Callable[[dict[str, Any]], object]
) -> None:
    _edit_manifest(dataset, edit)
    with pytest.raises(ValidationError):
        load_split_manifest(dataset)


def test_missing_manifest_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="manifest"):
        load_split_manifest(tmp_path)
