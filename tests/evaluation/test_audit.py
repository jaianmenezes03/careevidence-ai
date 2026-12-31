"""Every kind of leak into evaluation material must be detected."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.audit import (
    AuditKind,
    DerivedCase,
    audit_derivations,
    audit_files,
    audit_open_splits,
    audit_records,
    require_clean,
)
from careevidence.evaluation.cases import SplitManifest, load_split_manifest
from careevidence.evaluation.contracts import CaseSubject, MetricResult, Origin, ToolCall
from careevidence.evaluation.identity import set_subject
from careevidence.ingestion.leakage import LeakKind
from tests.evaluation.builders import execution, result

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "data" / "fixtures" / "h1"
TRAIN, SELECTION, TEST = DatasetSplit.TRAIN, DatasetSplit.SELECTION, DatasetSplit.TEST
TRAIN_CASE, SELECTION_CASE, TEST_CASE = "case_syn_001", "case_syn_007", "case_syn_011"


@pytest.fixture(scope="module")
def manifest() -> SplitManifest:
    return load_split_manifest(DATASET)


def _of_case(case_id: str, split: DatasetSplit = TRAIN, **change: object) -> MetricResult:
    subject = CaseSubject(kind="case", case_id=case_id, execution_id="execution_1")
    return result(subject=subject, split=split, **change)


def test_committed_evaluation_files_are_clean(manifest: SplitManifest) -> None:
    assert audit_files(ROOT / "evals", manifest) == ()


def test_every_committed_record_says_that_it_is_simulated() -> None:
    """No candidate ran yet. A measured record belongs in a report, not among the fixtures."""
    origin = re.compile(r'"origin":\s*"(\w+)"')
    texts = [p.read_text(encoding="utf-8") for p in (ROOT / "evals" / "fixtures").rglob("*.json*")]
    assert {value for text in texts for value in origin.findall(text)} == {"simulated"}


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ('{"case_id": "case_syn_011"}', AuditKind.HELD_OUT_CASE),
        ("note: based on CASE_SYN_024_v2", AuditKind.HELD_OUT_CASE),
        ('{"patient_id": "patient_syn_06"}', AuditKind.HELD_OUT_PATIENT),
        ('{"reference": "Patient/patient.syn.12"}', AuditKind.HELD_OUT_PATIENT),
        ("group: group_syn_06", AuditKind.HELD_OUT_GROUP),
        ("style: style_f", AuditKind.HELD_OUT_GROUP),
    ],
)
def test_held_out_identifier_in_a_file_is_found(
    tmp_path: Path, manifest: SplitManifest, text: str, kind: AuditKind
) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "fixture.yaml").write_text(text, encoding="utf-8")
    findings = audit_files(tmp_path, manifest)
    assert [finding.kind for finding in findings] == [kind]
    assert "nested/fixture.yaml" in findings[0].detail
    with pytest.raises(ValidationError, match=kind.value):
        require_clean(findings)


def test_similar_identifiers_are_not_a_leak(tmp_path: Path, manifest: SplitManifest) -> None:
    text = "case_syn_0110 patient_syn_061 case_syn_001 lifestyle_f case_fixture_1"
    (tmp_path / "fixture.txt").write_text(text, encoding="utf-8")
    assert audit_files(tmp_path, manifest) == ()
    require_clean(())


def test_file_that_cannot_be_checked_is_not_clean(tmp_path: Path, manifest: SplitManifest) -> None:
    (tmp_path / "fixture.bin").write_bytes(b"\xff\xfe\x00")
    assert [f.kind for f in audit_files(tmp_path, manifest)] == [AuditKind.UNREADABLE]
    with pytest.raises(ValidationError, match="does not exist"):
        audit_files(tmp_path / "missing", manifest)


@pytest.mark.parametrize(
    ("cases", "kinds"),
    [
        ([DerivedCase("case_new", TRAIN, TRAIN_CASE)], []),
        ([DerivedCase("case_new", TRAIN, SELECTION_CASE)], [AuditKind.DERIVED_ACROSS_SPLITS]),
        ([DerivedCase("case_new", TRAIN, TEST_CASE)], [AuditKind.HELD_OUT_CASE]),
        ([DerivedCase("case_new", TEST, TEST_CASE)], [AuditKind.HELD_OUT_CASE]),
        ([DerivedCase("case_new", TRAIN, "case_nobody")], [AuditKind.UNKNOWN_CASE]),
        (
            [
                DerivedCase("case_second", SELECTION, "case_first"),
                DerivedCase("case_first", SELECTION, TRAIN_CASE),
            ],
            [AuditKind.DERIVED_ACROSS_SPLITS] * 2,
        ),
        (
            [DerivedCase("case_a", TRAIN, "case_b"), DerivedCase("case_b", TRAIN, "case_a")],
            [AuditKind.UNKNOWN_CASE] * 2,
        ),
    ],
)
def test_derived_case_must_stay_in_the_split_of_its_origin(
    manifest: SplitManifest, cases: list[DerivedCase], kinds: list[AuditKind]
) -> None:
    assert [finding.kind for finding in audit_derivations(cases, manifest)] == kinds


@pytest.mark.parametrize("case_id", [TRAIN_CASE, "case_same"])
def test_derived_case_cannot_reuse_an_id(manifest: SplitManifest, case_id: str) -> None:
    cases = [DerivedCase(case_id, TRAIN, "case_syn_002")] * (1 if case_id == TRAIN_CASE else 2)
    with pytest.raises(ValidationError, match="already"):
        audit_derivations(cases, manifest)


def test_records_of_one_open_split_are_clean(manifest: SplitManifest) -> None:
    records = [result(), _of_case(TRAIN_CASE), execution(), execution(case_id=TRAIN_CASE)]
    assert audit_records(records, manifest) == ()
    assert audit_records([], manifest) == ()


def test_results_that_mix_splits_are_found(manifest: SplitManifest) -> None:
    records = [_of_case(TRAIN_CASE), _of_case(SELECTION_CASE, SELECTION)]
    assert [f.kind for f in audit_records(records, manifest)] == [AuditKind.MIXED_SPLITS]


def test_simulated_and_measured_records_reported_together_are_found(
    manifest: SplitManifest,
) -> None:
    measured = _of_case(TRAIN_CASE, origin=Origin.MEASURED)
    for simulated in (_of_case(TRAIN_CASE), execution(case_id=TRAIN_CASE)):
        findings = audit_records([measured, simulated], manifest)
        assert [f.kind for f in findings] == [AuditKind.MIXED_ORIGINS]
    assert audit_records([measured], manifest) == ()


def test_result_under_the_wrong_split_is_found(manifest: SplitManifest) -> None:
    findings = audit_records([_of_case(SELECTION_CASE, TRAIN)], manifest)
    assert [finding.kind for finding in findings] == [AuditKind.WRONG_SPLIT]


def test_only_a_simulated_record_can_use_an_unknown_case(manifest: SplitManifest) -> None:
    assert audit_records([_of_case("case_fixture_9")], manifest) == ()
    measured = _of_case("case_fixture_9", origin=Origin.MEASURED)
    assert [f.kind for f in audit_records([measured], manifest)] == [AuditKind.UNKNOWN_CASE]


def test_any_use_of_held_out_data_in_a_record_is_found(manifest: SplitManifest) -> None:
    foreign = ToolCall(name="get_chart", arguments={"filter": ["patient_syn_06"]})
    for record, kind in (
        (_of_case(TEST_CASE, TEST), AuditKind.HELD_OUT_CASE),
        (execution(case_id=TEST_CASE), AuditKind.HELD_OUT_CASE),
        (execution(tool_calls=(foreign,)), AuditKind.HELD_OUT_PATIENT),
        (
            execution(context=(), retrieved=(), draft=None, output="case_syn_023"),
            AuditKind.HELD_OUT_CASE,
        ),
        (result(split=TEST), AuditKind.HELD_OUT_SPLIT),
        (
            result(
                split=TEST,
                metric_id="requirements.f1_macro",
                subject=set_subject(["case_a", "case_b"]),
            ),
            AuditKind.HELD_OUT_SPLIT,
        ),
    ):
        assert kind in {finding.kind for finding in audit_records([record], manifest)}


@pytest.mark.parametrize("separator", ["\n", "\t", "\\n", "\u00e9 "])
def test_escaped_text_does_not_hide_an_identifier(
    tmp_path: Path, manifest: SplitManifest, separator: str
) -> None:
    record = execution(output=f"Chart{separator}patient_syn_06")
    for text in (record.model_dump_json(), json.dumps(record.model_dump_json())):
        (tmp_path / "fixture.json").write_text(text, encoding="utf-8")
        assert [f.kind for f in audit_files(tmp_path, manifest)] == [AuditKind.HELD_OUT_PATIENT]
    assert [f.kind for f in audit_records([record], manifest)] == [AuditKind.HELD_OUT_PATIENT]


def test_identifier_written_with_unicode_escapes_is_found(
    tmp_path: Path, manifest: SplitManifest
) -> None:
    (tmp_path / "fixture.json").write_text(r'"\u0063ase_syn_011"', encoding="utf-8")
    assert [f.kind for f in audit_files(tmp_path, manifest)] == [AuditKind.HELD_OUT_CASE]


def test_planted_duplicate_between_open_splits_is_found(tmp_path: Path) -> None:
    shutil.copytree(DATASET, tmp_path, dirs_exist_ok=True)
    (tmp_path / "oracle" / "test.jsonl").unlink()
    source, target = (
        next(tmp_path.glob(f"fhir/*/{patient}.json"))
        for patient in ("patient_syn_01", "patient_syn_04")
    )

    def document(path: Path) -> tuple[dict[str, object], dict[str, str]]:
        bundle = json.loads(path.read_bytes())
        entry = next(
            e["resource"]
            for e in bundle["entry"]
            if e["resource"]["resourceType"] == "DocumentReference"
        )
        return bundle, entry["content"][0]["attachment"]

    text = document(source)[1]["data"]
    bundle, attachment = document(target)
    attachment["data"] = text
    target.write_text(json.dumps(bundle), encoding="utf-8")
    kinds = {finding.kind for finding in audit_open_splits(tmp_path).findings}
    assert LeakKind.DUPLICATE_TEXT in kinds
