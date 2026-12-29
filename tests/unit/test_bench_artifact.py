"""The committed files of CareEvidenceBench: they match a fresh build and the readers accept them.

``poe bench-check`` compares every record and page. Here the pages are only the ones of the sample.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.bench import ABSENT_SLICES, BenchCase
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.cases import SplitManifest, load_cases
from careevidence.ingestion.bench import artifact
from careevidence.ingestion.bench.artifact import (
    SPLITS,
    VERSION,
    Bench,
    build_bench,
    render_artifact,
    render_content,
)
from careevidence.ingestion.bench.catalog import CLUSTERS
from careevidence.ingestion.bench.labels import parse_labels, parse_tables
from careevidence.ingestion.bench.pages import PLAIN_PAGE, page_file
from careevidence.ingestion.bench.plan import PageLayout
from careevidence.ingestion.bench.records import document_text, reference_of
from careevidence.ingestion.corpus import Corpus, render_corpus
from careevidence.ingestion.leakage import label_markers
from careevidence.ingestion.validation import IssueKind, ValidationIssue

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parents[2] / "data"
COMMITTED = DATA / "bench" / "artifact"
SAMPLE = COMMITTED / "sample"


@pytest.fixture(scope="module")
def bench() -> Bench:
    return build_bench(DATA)


@pytest.fixture(scope="module")
def cases() -> tuple[BenchCase, ...]:
    return tuple(
        case
        for split in SPLITS
        for case in parse_labels((COMMITTED / "oracle" / f"{split.value}.jsonl").read_bytes())
    )


def _manifest(name: str) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads((COMMITTED / "manifests" / name).read_bytes())
    return payload


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _listed() -> dict[str, str]:
    lines = (COMMITTED / "manifests" / "files.sha256").read_text(encoding="utf-8").splitlines()
    pairs = [line.split("  ", 1) for line in lines]
    assert len({path for _, path in pairs}) == len(pairs)
    return {path: digest for digest, path in pairs}


def _sampled() -> dict[str, bytes]:
    files = (p for p in SAMPLE.rglob("*") if p.is_file())
    return {p.relative_to(SAMPLE).as_posix(): p.read_bytes() for p in files}


def _with_confirmation() -> dict[str, Any]:
    """Version 0.1 has no ``confirmation``, and the reader asks for it. This one is invented."""
    payload = _manifest("splits.json")
    payload["splits"].setdefault(
        "confirmation",
        {
            "groups": ["stand-in group"],
            "patients": ["stand-in patient"],
            "template_families": ["stand-in style"],
            "cases": ["stand-in case"],
            "oracle_sha256": "0" * 64,
        },
    )
    return payload


def test_a_fresh_build_gives_the_committed_labels_records_and_sample(bench: Bench) -> None:
    listed = _listed()
    records = {f"fhir/{path}": data for path, data in render_corpus(bench.corpus).items()}
    assert {p: _sha256(data) for p, data in records.items()} == {
        path: digest for path, digest in listed.items() if path.startswith("fhir/")
    }
    assert {page_file(r) for _, r in bench.documents()} == listed.keys() - records.keys()

    wanted = {path for path in _sampled() if path.endswith(".pdf")}
    bundles = tuple(
        b for b in bench.corpus.bundles if any(f"/{b.patient_id}/" in path for path in wanted)
    )
    content = render_content(replace(bench, corpus=Corpus(bundles)))
    assert all(listed[path] == _sha256(data) for path, data in content.items())

    fresh = render_artifact(bench, records | content)
    # These two describe every page, and only ``poe bench-check`` draws them all.
    whole = {"manifests/files.sha256", "manifests/manifest.json"}
    on_disk = {p.relative_to(COMMITTED).as_posix() for p in COMMITTED.rglob("*") if p.is_file()}
    assert fresh.keys() == on_disk
    assert [p for p in sorted(on_disk - whole) if (COMMITTED / p).read_bytes() != fresh[p]] == []
    summary = json.loads(fresh["manifests/manifest.json"])
    committed = _manifest("manifest.json")
    assert summary.pop("content") != committed.pop("content")
    assert summary == committed


def test_the_evaluation_reader_accepts_the_splits(
    cases: tuple[BenchCase, ...], tmp_path: Path
) -> None:
    payload = _with_confirmation()
    manifest = SplitManifest.model_validate_json(json.dumps(payload))
    for split in SPLITS:
        members = manifest.splits[split]
        held = [bench for bench in cases if bench.case.split is split]
        assert members.cases == tuple(bench.case.case_id for bench in held)
        assert members.planned_queries() == {
            bench.case.case_id: tuple(query.query_id for query in bench.queries) for bench in held
        }
        assert {
            key: (k.wording.value, k.channel.value) for key, k in members.query_kinds.items()
        } == {
            query.query_id: (query.wording.value, query.channel.value)
            for bench in held
            for query in bench.queries
        }
    shutil.copytree(COMMITTED / "oracle", tmp_path / "oracle")
    (tmp_path / "manifests").mkdir()
    (tmp_path / "manifests" / "splits.json").write_text(json.dumps(payload), encoding="utf-8")
    read = load_cases(tmp_path, SPLITS)
    assert read == tuple(sorted((b.case for b in cases), key=lambda case: case.case_id))


def test_the_manifest_describes_the_labels(cases: tuple[BenchCase, ...]) -> None:
    manifest = _manifest("manifest.json")
    assert manifest["version"] == VERSION
    assert manifest["reviewed_by_a_person"] is False
    assert manifest["absent_splits"] == ["confirmation", "test"]
    assert (
        manifest["absent_slices"] == sorted(ABSENT_SLICES) == ["multi_document", "structured_value"]
    )
    assert manifest["splits"].keys() == {"train", "selection"}
    for split in SPLITS:
        summary = manifest["splits"][split.value]
        held = [bench for bench in cases if bench.case.split is split]
        assert summary["cases"] == len(held)
        assert summary["queries"] == sum(len(bench.queries) for bench in held)
        assert not summary["slices"].keys() & set(ABSENT_SLICES)
        for tag, count in summary["slices"].items():
            assert count["cases"] == sum(tag in bench.case.slice_tags for bench in held) > 0
        for cluster_id, members in summary["clusters"].items():
            own = [bench.case for bench in held if bench.cluster_id == cluster_id]
            assert members["cases"] == [case.case_id for case in own]
            assert members["patients"] == sorted({case.patient_id for case in own})


def test_every_patient_with_records_is_in_one_cluster() -> None:
    manifest = _manifest("manifest.json")
    named = [
        patient
        for split in manifest["splits"].values()
        for cluster in split["clusters"].values()
        for patient in (*cluster["patients"], *cluster["background_patients"])
    ]
    stems = [Path(path).stem for path in _listed() if path.startswith("fhir/")]
    assert sorted(named) == sorted(stem for stem in stems if stem != "shared")


def test_the_hashes_match_the_files() -> None:
    manifest = _manifest("manifest.json")
    content = manifest["content"]
    assert _sha256((COMMITTED / content["list"]).read_bytes()) == content["list_sha256"]
    assert content["files"] == len(_listed())
    tables = (COMMITTED / "truth" / "tables.jsonl").read_bytes()
    assert _sha256(tables) == manifest["tables_sha256"]
    assert {table.file for table in parse_tables(tables)} <= _listed().keys()
    texts = (DATA / "bench" / "public_texts.json").read_bytes()
    assert _sha256(texts) == manifest["public_texts_sha256"]
    assert _manifest("splits.json")["corpus_sha256"] == manifest["corpus_sha256"]


def test_the_sample_has_every_layout_and_no_label(
    bench: Bench, cases: tuple[BenchCase, ...]
) -> None:
    sampled, listed = _sampled(), _listed()
    assert {path: _sha256(data) for path, data in sampled.items()} == {
        path: listed[path] for path in sampled
    }
    documents = {page_file(r): r for _, r in bench.documents()}
    pages = {path: documents[path] for path in sampled if path.endswith(".pdf")}
    layouts = {bench.pages.get(reference_of(r), PLAIN_PAGE).layout for r in pages.values()}
    assert layouts == set(PageLayout)
    markers = label_markers(tuple(b.case for b in cases)) | {
        query.query_id for b in cases for query in b.queries
    }
    texts = [
        *listed,
        *(data.decode("latin-1") for data in sampled.values()),
        *(document_text(r) for r in pages.values()),
    ]
    assert [m for m in markers if any(m in text for text in texts)] == []


def test_an_incomplete_bench_is_refused() -> None:
    with pytest.raises(ValidationError, match="train is incomplete"):
        build_bench(DATA, CLUSTERS[:1])


def test_a_bench_with_invalid_records_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    issue = ValidationIssue(IssueKind.SCHEMA, "a.json", "broken")
    monkeypatch.setattr(artifact, "validate_corpus", lambda *_: (issue,))
    with pytest.raises(ValidationError, match="records have 1 problems"):
        build_bench(DATA, CLUSTERS[:1])


def test_a_bench_with_a_wrong_label_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The background patients are put in a split that is not the one of their cluster."""
    monkeypatch.setattr(artifact, "BackgroundPatient", lambda *_: _Elsewhere())
    with pytest.raises(ValidationError, match="The bench has"):
        build_bench(DATA, CLUSTERS[:1])


class _Elsewhere:
    cluster_id = "cbg_000000000000"
    split = DatasetSplit.CONFIRMATION
