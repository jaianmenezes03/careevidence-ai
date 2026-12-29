"""The committed CareEvidenceBench can be searched and judged. No ranking is measured here.

The labels of ``confirmation`` are never opened: only its records and pages are checked.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.documents import RowSpan
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference
from careevidence.evaluation.scorers.retrieval import QuoteTarget
from careevidence.ingestion.bench.plan import PageLayout
from careevidence.ingestion.chunking import SplitterConfig
from careevidence.retrieval.scope import PatientSearchScope, PatientSource, Visibility
from tests.contract.fhir_contract import FIXTURE_DIR, scope_for
from tests.retrieval.evaluation import artifact as artifact_module
from tests.retrieval.evaluation.artifact import PINNED, BenchArtifact, open_artifact
from tests.retrieval.evaluation.bench import BenchQuestion, bench_questions
from tests.retrieval.evaluation.executions import BlockPlace, source_ranges
from tests.retrieval.evaluation.pages import page_places
from tests.retrieval.evaluation.reachability import unreachable_quotes

DATA = FIXTURE_DIR.parents[1]
READ = (DatasetSplit.TRAIN, DatasetSplit.SELECTION)


@pytest.fixture(scope="module")
def bench() -> BenchArtifact:
    return open_artifact(DATA, READ)


@pytest.fixture(scope="module")
def places(bench: BenchArtifact) -> Mapping[FhirReference, Mapping[str, BlockPlace]]:
    """The place of every block. One page that differs from the bench refuses them all."""
    return page_places(bench.corpus.texts, bench.corpus.pages, bench.tables)


def quotes(question: BenchQuestion) -> set[QuoteTarget]:
    return {
        target
        for need in question.label.needs
        for alternative in need.alternatives
        for target in alternative
        if isinstance(target, QuoteTarget)
    }


def test_only_the_named_splits_are_opened(bench: BenchArtifact) -> None:
    assert {case.case.split for case in bench.cases} == set(READ)
    assert len(bench.cases) == 172
    questions = bench_questions(bench.cases)
    assert (len(questions), sum(item.is_primary for item in questions)) == (460, 132)


def test_every_page_has_its_place_in_the_source_text(
    bench: BenchArtifact, places: Mapping[FhirReference, Mapping[str, BlockPlace]]
) -> None:
    """A reader that loses a line after the first block is refused by ``page_places``."""
    assert places.keys() == bench.corpus.texts.keys()


def test_only_a_partial_scan_loses_its_first_lines(bench: BenchArtifact) -> None:
    """``page_places`` cannot see this loss, because it does not know the layout of a page."""
    partial = {
        reference
        for reference, page in bench.corpus.layouts.items()
        if page.layout is PageLayout.PARTIAL_SCAN
    }
    cut = {
        reference
        for reference, page in bench.corpus.pages.items()
        if not bench.corpus.texts[reference].lstrip().startswith(page.blocks[0].text)
    }
    assert cut == partial != set()


def test_every_chunk_has_its_place_in_the_source_text(
    bench: BenchArtifact, places: Mapping[FhirReference, Mapping[str, BlockPlace]]
) -> None:
    with_rows = 0
    for item in bench.corpus.chunks:
        assert isinstance(item.source, PatientSource)
        reference = item.source.pointer.reference
        ranges = source_ranges(item, places)
        assert ranges
        shown = item.chunk.text.replace(r"\|", "|")  # A table in a chunk escapes its bars.
        assert all(bench.corpus.texts[reference][a:b] in shown for a, b in ranges)
        with_rows += any(isinstance(span, RowSpan) for span in item.chunk.sources)
    assert with_rows > 0


def test_a_search_can_find_every_quote(
    bench: BenchArtifact, places: Mapping[FhirReference, Mapping[str, BlockPlace]]
) -> None:
    checked = 0
    for question in bench_questions(bench.cases):
        patient = scope_for(question.case.patient_id, question.case.tenant_id)
        assert not unreachable_quotes(question, bench.corpus.chunks, places, patient=patient)
        checked += len(quotes(question))
    assert checked == 418


def test_a_case_sees_the_chunks_that_its_label_counts(bench: BenchArtifact) -> None:
    by_patient: dict[tuple[str, str], list[PatientSource]] = {}
    for item in bench.corpus.chunks:
        assert isinstance(item.source, PatientSource)
        key = (item.source.tenant_id, item.source.patient_id)
        by_patient.setdefault(key, []).append(item.source)
    for labelled in bench.cases:
        case = labelled.case
        scope = PatientSearchScope(scope_for(case.patient_id, case.tenant_id), case.as_of)
        own = by_patient[case.tenant_id, case.patient_id]
        visible = [s for s in own if scope.visibility(s) is Visibility.VISIBLE]
        assert len(visible) == labelled.chart.chunks > 0


def test_another_artifact_is_refused() -> None:
    for pin, message in (
        (replace(PINNED, version="0.1.0"), "unexpected version"),
        (replace(PINNED, manifest_sha256="0" * 64), "manifest is not the pinned one"),
        (replace(PINNED, splits_sha256="0" * 64), "not the pinned one"),
    ):
        with pytest.raises(ValidationError, match=message):
            open_artifact(DATA, READ, pin)


def test_the_held_out_split_is_refused() -> None:
    with pytest.raises(ValidationError, match="held out"):
        open_artifact(DATA, (*READ, DatasetSplit.TEST))


def test_changed_tables_are_refused(tmp_path: Path) -> None:
    shutil.copytree(DATA / "bench" / "artifact", tmp_path / "bench" / "artifact")
    path = tmp_path / "bench" / "artifact" / "truth" / "tables.jsonl"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValidationError, match="tables do not match"):
        open_artifact(tmp_path, READ)


def test_another_splitter_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    other = SplitterConfig(min_tokens=SplitterConfig().min_tokens - 1)
    monkeypatch.setattr(artifact_module, "SplitterConfig", lambda: other)
    with pytest.raises(ValidationError, match="another splitter"):
        open_artifact(DATA, READ)


def test_records_of_another_build_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(artifact_module, "CLUSTERS", artifact_module.CLUSTERS[:1])
    with pytest.raises(ValidationError, match="records do not match"):
        open_artifact(DATA, READ)
