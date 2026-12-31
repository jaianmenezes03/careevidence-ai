"""Evaluation code reads only the splits it names, and never the held-out one."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.audit import (
    AuditKind,
    audit_files,
    audit_open_splits,
    audit_records,
)
from careevidence.evaluation.cases import (
    OPEN_SPLITS,
    SplitManifest,
    load_cases,
    load_split_manifest,
)
from careevidence.evaluation.contracts import Origin, SetSubject, Task
from careevidence.evaluation.scorers.abstention import AbstentionLabel
from tests.evaluation.builders import execution, result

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


# --- Version 2: no test split, or only a commitment to it -------------------

SEALED = {
    "groups": ["cluster_sealed"],
    "patients": ["patient_sealed"],
    "cases": ["case_sealed"],
    "commitments_hmac_sha256": {"oracle/test.jsonl": "c" * 64},
}


def second_version(payload: dict[str, Any], sealed: dict[str, Any] | None = None) -> None:
    del payload["splits"]["test"]
    payload["schema_version"] = 2
    payload["splits"]["train"]["queries"] = {"case_syn_001": ["query_1", "query_2"]}
    if sealed is not None:
        payload["sealed"] = sealed


def manifest(dataset: Path, sealed: dict[str, Any] | None = None) -> SplitManifest:
    _edit_manifest(dataset, lambda p: second_version(p, sealed))
    return load_split_manifest(dataset)


def test_a_dataset_can_exist_before_its_test_split(dataset: Path) -> None:
    found = manifest(dataset)
    assert set(found.splits) == set(OPEN_SPLITS)
    assert (found.held_out.cases, found.held_out.patients, found.held_out.groups) == ((), (), ())
    assert found.split_of("case_syn_001") is DatasetSplit.TRAIN
    with pytest.raises(ValidationError, match="held out"):
        load_cases(dataset, [DatasetSplit.TEST])


def test_a_sealed_test_split_is_known_by_its_ids_only(dataset: Path, tmp_path: Path) -> None:
    found = manifest(dataset, SEALED)
    assert found.split_of("case_sealed") is DatasetSplit.TEST
    folder = tmp_path / "fixtures"
    folder.mkdir()
    (folder / "a.txt").write_text("case_sealed patient.sealed cluster_sealed", encoding="utf-8")
    assert [finding.kind for finding in audit_files(folder, found)] == [
        AuditKind.HELD_OUT_CASE,
        AuditKind.HELD_OUT_PATIENT,
        AuditKind.HELD_OUT_GROUP,
    ]


@pytest.mark.parametrize(
    "edit",
    [
        lambda p: p["splits"].clear(),
        lambda p: p["splits"].update(test=p["splits"]["selection"] | {"cases": ["case_x"]}),
        lambda p: p["sealed"].update(commitments_hmac_sha256={}),
        lambda p: p["sealed"].update(commitments_hmac_sha256={"oracle/test.jsonl": "short"}),
        lambda p: p["sealed"].update(oracle_sha256="c" * 64),
        lambda p: p["sealed"].update(cases=["case_syn_001"]),
        lambda p: p["sealed"].update(patients=["patient_syn_01"]),
        lambda p: p["sealed"].update(groups=["group_syn_01"]),
        lambda p: p["sealed"].update(groups=["style_a"]),
        lambda p: p["splits"]["train"].update(queries={"case_syn_007": ["query_1"]}),
        lambda p: p["splits"]["train"].update(queries={"case_syn_001": ["query_1", "query_1"]}),
        lambda p: p["splits"]["selection"].update(queries={"case_syn_007": ["query_1"]}),
        lambda p: p["splits"]["train"].update(queries={"case_syn_001": []}),
        lambda p: p.update(schema_version=3),
    ],
)
def test_unusable_second_version_is_refused(
    dataset: Path, edit: Callable[[dict[str, Any]], object]
) -> None:
    def change(payload: dict[str, Any]) -> None:
        second_version(payload, json.loads(json.dumps(SEALED)))
        edit(payload)

    _edit_manifest(dataset, change)
    with pytest.raises(ValidationError, match="split manifest"):
        load_split_manifest(dataset)


def without_confirmation(payload: dict[str, Any]) -> None:
    second_version(payload)
    del payload["splits"]["confirmation"]


def test_a_dataset_can_list_only_some_open_splits(dataset: Path) -> None:
    _edit_manifest(dataset, without_confirmation)
    found = load_split_manifest(dataset)
    assert found.open_splits == (DatasetSplit.TRAIN, DatasetSplit.SELECTION)
    assert found.split_of("case_syn_001") is DatasetSplit.TRAIN
    # The oracle file is still on disk, but the manifest does not vouch for it.
    assert (dataset / "oracle" / "confirmation.jsonl").is_file()
    with pytest.raises(ValidationError, match="does not have the confirmation split"):
        load_cases(dataset, OPEN_SPLITS)


def test_an_absent_split_is_refused_before_any_label_is_opened(dataset: Path) -> None:
    _edit_manifest(dataset, without_confirmation)
    shutil.rmtree(dataset / "oracle")
    with pytest.raises(ValidationError, match="does not have the confirmation split"):
        load_cases(dataset, [DatasetSplit.TRAIN, DatasetSplit.CONFIRMATION])


def test_the_first_version_reads_its_open_splits_only(dataset: Path) -> None:
    assert load_split_manifest(dataset).open_splits == OPEN_SPLITS


def test_a_partial_dataset_is_audited_and_its_missing_patients_are_found(dataset: Path) -> None:
    contents: dict[str, bytes] = {}
    for split in (DatasetSplit.TRAIN, DatasetSplit.SELECTION):
        path = dataset / "oracle" / f"{split}.jsonl"
        cases = [json.loads(line) for line in path.read_bytes().splitlines()]
        for case in cases:
            case |= {"schema_version": 2, "must_abstain": True, "expected_requirements": []}
        contents[split] = "".join(json.dumps(case) + "\n" for case in cases).encode()
        path.write_bytes(contents[split])
    absent: list[str] = []

    def edit(payload: dict[str, Any]) -> None:
        absent.extend(payload["splits"]["confirmation"]["patients"])
        absent.extend(payload["splits"]["test"]["patients"])
        without_confirmation(payload)
        for split, content in contents.items():
            payload["splits"][split]["oracle_sha256"] = hashlib.sha256(content).hexdigest()

    _edit_manifest(dataset, edit)
    shutil.copytree(DATASET / "fhir", dataset / "fhir")
    findings = audit_open_splits(dataset).findings
    assert absent
    assert {finding.kind for finding in findings} == {"unassigned_patient"}
    assert len(findings) == len(absent)


def test_a_measured_record_of_an_absent_split_is_found(dataset: Path) -> None:
    """A result over a set of cases is known only by a hash, so its split is all there is."""
    _edit_manifest(dataset, without_confirmation)
    found = load_split_manifest(dataset)

    def kinds(split: DatasetSplit, origin: Origin = Origin.MEASURED) -> list[AuditKind]:
        subject = SetSubject(kind="set", members_sha256="d" * 64, size=4)
        metric = "requirements.f1_micro"
        aggregate = result(subject=subject, metric_id=metric, split=split, origin=origin)
        return [finding.kind for finding in audit_records([aggregate], found)]

    assert kinds(DatasetSplit.TRAIN) == []
    assert kinds(DatasetSplit.CONFIRMATION) == [AuditKind.UNKNOWN_SPLIT]
    assert kinds(DatasetSplit.CONFIRMATION, Origin.SIMULATED) == []
    assert kinds(DatasetSplit.TEST) == [AuditKind.HELD_OUT_SPLIT]


@pytest.mark.parametrize(
    "change",
    [
        {"sealed": SEALED},
        {"queries": {"case_syn_001": ["query_1"]}},
    ],
)
def test_the_first_version_has_no_field_of_the_second(
    dataset: Path, change: dict[str, Any]
) -> None:
    def edit(payload: dict[str, Any]) -> None:
        target = payload if "sealed" in change else payload["splits"]["train"]
        target.update(change)

    _edit_manifest(dataset, edit)
    with pytest.raises(ValidationError):
        load_split_manifest(dataset)


def test_the_second_version_must_say_which_cases_abstain(dataset: Path) -> None:
    """The reader of the first oracle format would drop the field without a word."""
    manifest(dataset)
    with pytest.raises(ValidationError, match="must_abstain"):
        load_cases(dataset, [DatasetSplit.TRAIN])


def test_a_dataset_of_the_second_version_is_read_with_its_labels(dataset: Path) -> None:
    path = dataset / "oracle" / "train.jsonl"
    cases = [json.loads(line) for line in path.read_bytes().splitlines()]
    for case in cases:
        case |= {"schema_version": 2, "must_abstain": True, "expected_requirements": []}
    content = "".join(json.dumps(case) + "\n" for case in cases).encode()
    path.write_bytes(content)

    def edit(payload: dict[str, Any]) -> None:
        second_version(payload)
        payload["splits"]["train"]["oracle_sha256"] = hashlib.sha256(content).hexdigest()

    _edit_manifest(dataset, edit)
    loaded = load_cases(dataset, [DatasetSplit.TRAIN])
    assert len(loaded) == len(cases)
    assert all(AbstentionLabel.from_oracle(case).must_abstain for case in loaded)


def test_a_measured_query_must_belong_to_its_case(dataset: Path) -> None:
    found = manifest(dataset)

    def kinds(case_id: str, query_id: str, origin: Origin = Origin.MEASURED) -> list[AuditKind]:
        run = execution(
            case_id=case_id,
            query_id=query_id,
            origin=origin,
            task=Task.RETRIEVAL,
            output=None,
            draft=None,
        )
        return [finding.kind for finding in audit_records([run], found)]

    assert kinds("case_syn_001", "query_2") == []
    assert kinds("case_syn_001", "query_9") == [AuditKind.UNKNOWN_QUERY]
    assert kinds("case_syn_002", "query_1") == [AuditKind.UNKNOWN_QUERY]
    assert kinds("case_syn_002", "query_1", Origin.SIMULATED) == []
