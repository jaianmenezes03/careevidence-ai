"""The committed dataset must have no leakage, and every kind of leak must be detected."""

from __future__ import annotations

import base64
import copy
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.corpus import Corpus, load_corpus, narrative_texts
from careevidence.ingestion.leakage import LeakKind, audit_leakage, require_no_leakage
from careevidence.ingestion.oracle import load_oracle
from careevidence.ingestion.splits import NEAR_DUPLICATE_THRESHOLD

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "h1"

type Dataset = tuple[Corpus, tuple[OracleCase, ...]]


@pytest.fixture(scope="module")
def dataset() -> Dataset:
    return load_corpus(FIXTURE_DIR / "fhir"), load_oracle(FIXTURE_DIR / "oracle")


def _kinds(dataset: Dataset) -> set[LeakKind]:
    return {finding.kind for finding in audit_leakage(*dataset).findings}


@pytest.mark.security
def test_committed_dataset_has_no_leakage(dataset: Dataset) -> None:
    audit = audit_leakage(*dataset)
    assert audit.findings == ()
    assert audit.max_cross_split_similarity < NEAR_DUPLICATE_THRESHOLD / 2
    require_no_leakage(audit)


@pytest.mark.security
def test_split_sizes_and_both_tenants_in_every_split(dataset: Dataset) -> None:
    _, cases = dataset
    assert Counter(c.split for c in cases) == {
        DatasetSplit.TRAIN: 12,
        DatasetSplit.SELECTION: 4,
        DatasetSplit.CONFIRMATION: 4,
        DatasetSplit.TEST: 4,
    }
    for split in DatasetSplit:
        assert len({c.tenant_id for c in cases if c.split is split}) == 2


@pytest.mark.security
def test_oracle_files_only_hold_their_own_split() -> None:
    for split in DatasetSplit:
        lines = (FIXTURE_DIR / "oracle" / f"{split.value}.jsonl").read_text("utf-8").splitlines()
        assert lines
        assert {json.loads(line)["split"] for line in lines} == {split.value}


def _move(
    cases: tuple[OracleCase, ...], selected: Callable[[OracleCase], bool]
) -> tuple[OracleCase, ...]:
    return tuple(replace(c, split=DatasetSplit.TRAIN) if selected(c) else c for c in cases)


@pytest.mark.security
def test_one_moved_case_leaks_its_patient(dataset: Dataset) -> None:
    corpus, cases = dataset
    target = next(c for c in cases if c.split is DatasetSplit.TEST)
    kinds = _kinds((corpus, _move(cases, lambda c: c.case_id == target.case_id)))
    assert LeakKind.SHARED_PATIENT in kinds


@pytest.mark.security
def test_one_moved_patient_leaks_style_and_text(dataset: Dataset) -> None:
    corpus, cases = dataset
    target = next(c for c in cases if c.split is DatasetSplit.TEST)
    moved = (corpus, _move(cases, lambda c: c.patient_id == target.patient_id))
    kinds = _kinds(moved)
    assert LeakKind.SHARED_PATIENT not in kinds
    assert {LeakKind.SHARED_STYLE, LeakKind.SHARED_GROUP, LeakKind.DUPLICATE_TEXT} <= kinds
    with pytest.raises(ValidationError, match="leakage"):
        require_no_leakage(audit_leakage(*moved))


def _first_text(dataset: Dataset, split: DatasetSplit) -> str:
    corpus, cases = dataset
    patients = {c.patient_id for c in cases if c.split is split}
    return next(
        text
        for b in corpus.bundles
        if b.patient_id in patients
        for r in b.resources
        if r["resourceType"] == "DocumentReference"
        for text in narrative_texts(r)
    )


def _plant(dataset: Dataset, text: str) -> Dataset:
    """Overwrite one training document with the given text."""
    corpus, cases = dataset
    planted = copy.deepcopy(corpus)
    patients = {c.patient_id for c in cases if c.split is DatasetSplit.TRAIN}
    document = next(
        r
        for b in planted.bundles
        if b.patient_id in patients
        for r in b.resources
        if r["resourceType"] == "DocumentReference"
    )
    data = base64.b64encode(text.encode("utf-8")).decode("ascii")
    document["content"][0]["attachment"]["data"] = data
    return planted, cases


@pytest.mark.security
def test_planted_exact_and_near_duplicates_detected(dataset: Dataset) -> None:
    text = _first_text(dataset, DatasetSplit.TEST)
    assert LeakKind.DUPLICATE_TEXT in _kinds(_plant(dataset, text))
    edited = _kinds(_plant(dataset, text + " One extra closing remark."))
    assert edited == {LeakKind.NEAR_DUPLICATE_TEXT}


@pytest.mark.security
@pytest.mark.parametrize(
    "marker",
    ["case_syn_024", "ev_syn_002_1_01", "prompt_injection", "style_f", "gold_evidence_ids"],
)
def test_planted_label_detected(dataset: Dataset, marker: str) -> None:
    assert LeakKind.LABEL_IN_CONTENT in _kinds(_plant(dataset, f"Archived remark {marker} end"))


@pytest.mark.security
def test_unlabeled_or_unknown_patients_detected(dataset: Dataset) -> None:
    corpus, cases = dataset
    patient = cases[0].patient_id
    without_labels = tuple(c for c in cases if c.patient_id != patient)
    assert LeakKind.UNASSIGNED_PATIENT in _kinds((corpus, without_labels))
    without_records = Corpus(tuple(b for b in corpus.bundles if b.patient_id != patient))
    assert LeakKind.UNASSIGNED_PATIENT in _kinds((without_records, cases))
