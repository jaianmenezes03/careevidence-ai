"""Dataset validation accepts the committed data and rejects each kind of corruption."""

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from careevidence.cli.main import app
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.corpus import Corpus, load_corpus
from careevidence.ingestion.manifest import check_manifest, load_sources
from careevidence.ingestion.validation import IssueKind, load_fhir_schema, validate_corpus

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
SCHEMA = DATA_DIR / "schemas" / "fhir-r4-4.0.1.schema.json.zip"

type Edit = Callable[[dict[str, Any]], object]


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return load_corpus(DATA_DIR / "fixtures" / "h1" / "fhir")


def _kinds(corpus: Corpus) -> set[IssueKind]:
    return {issue.kind for issue in validate_corpus(corpus, DATA_DIR)}


@pytest.mark.unit
def test_committed_corpus_is_valid(corpus: Corpus) -> None:
    assert validate_corpus(corpus, DATA_DIR) == ()


def _corrupt(corpus: Corpus, resource_type: str, edit: Edit) -> Corpus:
    """Apply an edit to the first matching resource of the first patient bundle."""
    bundle = next(b for b in corpus.bundles if b.patient_id is not None)
    changed = copy.deepcopy(bundle)
    edit(next(r for r in changed.resources if r["resourceType"] == resource_type))
    return Corpus((*(b for b in corpus.bundles if b.patient_id is None), changed))


def _coding(resource: dict[str, Any], **values: str) -> None:
    resource["code"]["coding"][0].update(values)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("resource_type", "edit", "expected"),
    [
        ("Patient", lambda r: r.update(unknownField=1), IssueKind.SCHEMA),
        ("Patient", lambda r: r.update(gender=7), IssueKind.SCHEMA),
        ("Observation", lambda r: r.pop("code"), IssueKind.SCHEMA),
        ("Patient", lambda r: r.update(birthDate="12/31/1980"), IssueKind.SCHEMA),
        ("Patient", lambda r: r.update(birthDate="1981-02-30"), IssueKind.DATE),
        (
            "Encounter",
            lambda r: r["period"].update(end="2001-01-01T00:00:00+00:00"),
            IssueKind.DATE,
        ),
        (
            "Encounter",
            lambda r: r["subject"].update(reference="Patient/patient.syn.99"),
            IssueKind.REFERENCE,
        ),
        (
            "Encounter",
            lambda r: r["subject"].update(reference="https://example.org/Patient/x"),
            IssueKind.REFERENCE,
        ),
        ("Condition", lambda r: r.pop("subject"), IssueKind.OWNERSHIP),
        ("Patient", lambda r: r["meta"]["tag"][0].update(code="tenant_beta"), IssueKind.OWNERSHIP),
        (
            "Patient",
            lambda r: r["identifier"][0].update(value="patient_syn_02"),
            IssueKind.IDENTITY,
        ),
        ("Patient", lambda r: r["meta"].update(versionId="2"), IssueKind.IDENTITY),
        ("Patient", lambda r: r.pop("extension"), IssueKind.IDENTITY),
        ("Patient", lambda r: r.pop("identifier"), IssueKind.IDENTITY),
        ("Patient", lambda r: r.update(id="1"), IssueKind.IDENTITY),
        ("Patient", lambda r: r.pop("meta"), IssueKind.OWNERSHIP),
        ("Condition", lambda r: _coding(r, system="http://snomed.info/sct"), IssueKind.TERMINOLOGY),
        (
            "Condition",
            lambda r: _coding(r, system="http://loinc.org", code="55757-9"),
            IssueKind.TERMINOLOGY,
        ),
    ],
)
def test_corrupted_resource_rejected(
    corpus: Corpus, resource_type: str, edit: Edit, expected: IssueKind
) -> None:
    assert expected in _kinds(_corrupt(corpus, resource_type, edit))


@pytest.mark.unit
def test_unsupported_resource_type_rejected(corpus: Corpus) -> None:
    assert IssueKind.SCHEMA in _kinds(
        _corrupt(corpus, "Condition", lambda r: r.update(resourceType="Claim"))
    )


@pytest.mark.unit
def test_modified_schema_rejected(tmp_path: Path) -> None:
    target = tmp_path / SCHEMA.name
    target.write_bytes(SCHEMA.read_bytes()[:-1])
    with pytest.raises(ValidationError, match="schema"):
        load_fhir_schema(target)


@pytest.fixture
def data_copy(tmp_path: Path) -> Path:
    return Path(shutil.copytree(DATA_DIR, tmp_path / "data"))


def _edit_json(path: Path, edit: Edit) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    edit(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")


@pytest.mark.unit
def test_manifest_detects_changed_missing_and_unregistered_files(data_copy: Path) -> None:
    check_manifest(data_copy)
    policy = data_copy / "policies" / "device.json"
    original = policy.read_bytes()
    policy.write_bytes(original + b"\n")
    with pytest.raises(ValidationError, match=r"policies/device\.json"):
        check_manifest(data_copy)
    policy.unlink()
    with pytest.raises(ValidationError, match=r"policies/device\.json"):
        check_manifest(data_copy)
    policy.write_bytes(original)
    (data_copy / "downloads").mkdir()
    (data_copy / "downloads" / "cms.csv").write_text("x", encoding="utf-8")
    with pytest.raises(ValidationError, match=r"downloads/cms\.csv"):
        check_manifest(data_copy)


@pytest.mark.unit
@pytest.mark.parametrize("version", ["4.3.0", "5.0.0"])
def test_wrong_fhir_version_rejected(data_copy: Path, version: str) -> None:
    _edit_json(data_copy / "manifest.json", lambda m: m.update(fhir_version=version))
    with pytest.raises(ValidationError, match="FHIR version"):
        check_manifest(data_copy)


@pytest.mark.unit
def test_source_that_is_not_approved_cannot_own_files(data_copy: Path) -> None:
    def ingest_cms(payload: dict[str, Any]) -> None:
        cms = next(s for s in payload["sources"] if s["source_id"] == "cms-coverage")
        cms["paths"] = ["downloads/"]

    _edit_json(data_copy / "sources.json", ingest_cms)
    with pytest.raises(ValidationError, match="cms-coverage"):
        load_sources(data_copy)


@pytest.mark.unit
def test_validate_command_exit_codes(data_copy: Path) -> None:
    runner = CliRunner()
    valid = runner.invoke(app, ["validate-dataset", "--data-dir", str(data_copy)])
    assert valid.exit_code == 0, valid.output
    assert json.loads(valid.output)["issues"] == 0

    record = data_copy / "fixtures" / "h1" / "fhir" / "tenant_alpha" / "patient_syn_01.json"
    _edit_json(record, lambda b: b["entry"][0]["resource"].update(unknownField=1))
    invalid = runner.invoke(app, ["validate-dataset", "--data-dir", str(data_copy)])
    assert invalid.exit_code == 1
    assert "patient_syn_01.json" in invalid.output
