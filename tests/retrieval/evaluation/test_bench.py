"""The bench labels become questions that the H6 scorers can judge. No bench split exists yet.

The cases here are written by hand, so nothing in this file is a reported result.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Collection
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.bench import (
    AbstentionReason,
    BenchCase,
    DecidingFact,
    Quote,
    RequirementLabel,
)
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.cases import load_cases
from careevidence.evaluation.contracts import (
    FhirLocation,
    Passage,
    ResultStatus,
    RetrievedItem,
    Task,
)
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    QuoteTarget,
    Relevance,
    SourceTarget,
    score_retrieval,
)
from careevidence.ingestion.bench.labels import render_labels
from tests.evaluation.builders import evidence, execution
from tests.retrieval.evaluation import bench as bench_module
from tests.retrieval.evaluation.bench import BenchQuestion, bench_questions, load_bench
from tests.unit.test_bench_labels import COPY, COVER, FORM, abstaining, make_case

TRAIN, SELECTION = DatasetSplit.TRAIN, DatasetSplit.SELECTION
SIGNATURE = Quote(DecidingFact.SIGNATURE, "Signed by Ana Lima", ((32, 50),))
SERVICE_RANGES = ((11, 30), (58, 77))


def case_in(split: DatasetSplit) -> BenchCase:
    """The case of the label tests, with a second quote in its first form."""
    bench = make_case()
    first, *others = bench.evidence
    bench = replace(bench, evidence=(replace(first, quotes=(*first.quotes, SIGNATURE)), *others))
    if split is TRAIN:
        return bench
    name = split.value
    return replace(
        bench,
        case=replace(
            bench.case,
            case_id=f"cbc_{name}",
            patient_id=f"cbp_{name}",
            template_family=f"cbs_{name}",
            source_group_id=f"cbg_{name}",
            split=split,
        ),
        cluster_id=f"cbg_{name}",
        queries=tuple(replace(q, query_id=f"{q.query_id}_{name}") for q in bench.queries),
    )


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def write(root: Path, change: Callable[[dict[str, Any]], None] = lambda _: None) -> str:
    """Write an artifact with one case in each open split, and return its pin."""
    (root / "manifests").mkdir()
    (root / "oracle").mkdir()
    splits: dict[str, Any] = {}
    for split in (TRAIN, SELECTION, DatasetSplit.CONFIRMATION):
        bench = case_in(split)
        content = render_labels((bench,))
        (root / "oracle" / f"{split}.jsonl").write_bytes(content)
        splits[split.value] = {
            "groups": [bench.case.source_group_id],
            "patients": [bench.case.patient_id],
            "template_families": [bench.case.template_family],
            "cases": [bench.case.case_id],
            "oracle_sha256": sha(content),
            "queries": {bench.case.case_id: [q.query_id for q in bench.queries]},
            "query_kinds": {
                q.query_id: {"wording": q.wording.value, "channel": q.channel.value}
                for q in bench.queries
            },
        }
    manifest = {
        "schema_version": 2,
        "corpus_sha256": sha(b"corpus"),
        "policies_sha256": sha(b"policies"),
        "grouped_by": ["patient"],
        "near_duplicate_threshold": 0.5,
        "max_cross_split_similarity": 0.1,
        "splits": splits,
    }
    change(manifest)
    content = json.dumps(manifest).encode()
    (root / "manifests" / "splits.json").write_bytes(content)
    return sha(content)


def questions() -> dict[str, BenchQuestion]:
    return {item.query.query_id: item for item in bench_questions([case_in(TRAIN)])}


def test_the_pinned_artifact_gives_the_cases_of_the_named_splits(tmp_path: Path) -> None:
    pin = write(tmp_path)
    assert load_bench(tmp_path, [TRAIN], manifest_sha256=pin) == (case_in(TRAIN),)
    both = load_bench(tmp_path, [SELECTION, TRAIN, TRAIN], manifest_sha256=pin)
    assert both == (case_in(TRAIN), case_in(SELECTION))


def test_another_artifact_is_refused(tmp_path: Path) -> None:
    write(tmp_path)
    with pytest.raises(ValidationError, match="not the pinned one"):
        load_bench(tmp_path, [TRAIN], manifest_sha256=sha(b"other"))


def test_changed_labels_are_refused(tmp_path: Path) -> None:
    pin = write(tmp_path)
    path = tmp_path / "oracle" / "train.jsonl"
    path.write_bytes(path.read_bytes().replace(b"Which form?", b"Which note?"))
    with pytest.raises(ValidationError, match="does not match its manifest"):
        load_bench(tmp_path, [TRAIN], manifest_sha256=pin)


def test_labels_that_change_after_the_first_check_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin = write(tmp_path)

    def check_then_change(directory: Path, splits: Collection[DatasetSplit]) -> None:
        load_cases(directory, splits)
        path = directory / "oracle" / "train.jsonl"
        path.write_bytes(path.read_bytes().replace(b"Which form?", b"Which note?"))

    monkeypatch.setattr(bench_module, "load_cases", check_then_change)
    with pytest.raises(ValidationError, match="changed while being read"):
        load_bench(tmp_path, [TRAIN], manifest_sha256=pin)


def test_the_held_out_split_is_refused(tmp_path: Path) -> None:
    pin = write(tmp_path)
    with pytest.raises(ValidationError, match="held out"):
        load_bench(tmp_path, [TRAIN, DatasetSplit.TEST], manifest_sha256=pin)


@pytest.mark.parametrize("listed", [["cbq_1"], None])
def test_a_manifest_with_other_queries_is_refused(tmp_path: Path, listed: list[str] | None) -> None:
    def change(manifest: dict[str, Any]) -> None:
        train = manifest["splits"]["train"]
        train["queries"] = {} if listed is None else {"cbc_1": listed}
        train["query_kinds"] = {name: train["query_kinds"][name] for name in listed or ()}

    pin = write(tmp_path, change)
    with pytest.raises(ValidationError, match="other queries"):
        load_bench(tmp_path, [TRAIN], manifest_sha256=pin)


@pytest.mark.parametrize(
    ("query_id", "field", "value"),
    [
        ("cbq_1", "wording", "paraphrase"),
        ("cbq_1", "channel", "structured"),
        ("cbq_4", "channel", "text"),
        ("cbq_5", "wording", "identifier"),  # a query without an answer is checked too
    ],
)
def test_a_manifest_with_another_kind_of_query_is_refused(
    tmp_path: Path, query_id: str, field: str, value: str
) -> None:
    def change(manifest: dict[str, Any]) -> None:
        manifest["splits"]["train"]["query_kinds"][query_id][field] = value

    pin = write(tmp_path, change)
    with pytest.raises(ValidationError, match="another wording or channel"):
        load_bench(tmp_path, [TRAIN], manifest_sha256=pin)
    assert load_bench(tmp_path, [SELECTION], manifest_sha256=pin) == (case_in(SELECTION),)


def test_a_manifest_without_the_kinds_is_refused(tmp_path: Path) -> None:
    """The H6 reader accepts it, but then nobody could say which queries are primary."""
    pin = write(tmp_path, lambda manifest: manifest["splits"]["train"].pop("query_kinds"))
    with pytest.raises(ValidationError, match="another wording or channel"):
        load_bench(tmp_path, [TRAIN], manifest_sha256=pin)


def test_a_case_without_queries_gives_no_question(tmp_path: Path) -> None:
    bench = abstaining(AbstentionReason.POLICY_GAP, None)
    content = render_labels((bench,))

    def change(manifest: dict[str, Any]) -> None:
        (tmp_path / "oracle" / "train.jsonl").write_bytes(content)
        manifest["splits"]["train"] |= {
            "queries": {},
            "query_kinds": {},
            "oracle_sha256": sha(content),
        }

    pin = write(tmp_path, change)
    found = load_bench(tmp_path, [TRAIN], manifest_sha256=pin)
    assert found == (bench,)
    assert bench_questions(found) == ()


def test_every_quote_of_one_valid_copy_is_needed() -> None:
    form = SourceTarget(str(FORM), "tenant_alpha", "cbp_1")
    copy = SourceTarget(str(COPY), "tenant_alpha", "cbp_1")
    expected = EvidenceNeed(
        "form",
        (
            frozenset({QuoteTarget(form, SERVICE_RANGES), QuoteTarget(form, SIGNATURE.ranges)}),
            frozenset({QuoteTarget(copy, SERVICE_RANGES)}),
        ),
    )
    found = questions()
    for query_id in ("cbq_1", "cbq_2", "cbq_3"):
        label = found[query_id].label
        assert (label.case_id, label.split, label.query_id) == ("cbc_1", TRAIN, query_id)
        assert label.needs == (expected,)
        assert found[query_id].cluster_id == "cbg_1"


def test_a_contradiction_needs_its_two_sources_together() -> None:
    bench = case_in(TRAIN)
    form, *others = bench.case.expected
    disputed = replace(form, status=RequirementStatus.CONTRADICTORY)
    bench = replace(
        bench,
        case=replace(bench.case, expected=(disputed, *others)),
        requirements=(RequirementLabel("form", (("cbe_1", "cbe_2"),)), *bench.requirements[1:]),
    )
    (alternative,) = bench_questions([bench])[0].label.needs[0].alternatives
    assert len(alternative) == 3
    assert {t.source.source for t in alternative if isinstance(t, QuoteTarget)} == {
        str(FORM),
        str(COPY),
    }


def test_structured_evidence_is_a_source_and_not_a_passage() -> None:
    (need,) = questions()["cbq_4"].label.needs
    assert need.alternatives == (frozenset({SourceTarget(str(COVER), "tenant_alpha", "cbp_1")}),)


def test_only_answerable_text_descriptions_are_primary() -> None:
    assert {name for name, item in questions().items() if item.is_primary} == {"cbq_1"}


def retrieved(*ranges: tuple[int, int], patient_id: str = "cbp_1") -> RetrievedItem:
    location = FhirLocation(
        kind="fhir", reference=str(FORM), json_pointer="/content/0/attachment/data"
    )
    source = evidence(
        evidence_id="ev", tenant_id="tenant_alpha", patient_id=patient_id, location=location
    )
    return RetrievedItem(
        item_id="chunk",
        rank=1,
        score=1.0,
        evidence=(source,),
        passages=tuple(Passage(evidence_id="ev", start=a, end=b) for a, b in ranges),
    )


@pytest.mark.parametrize(
    ("item", "recall"),
    [
        (retrieved((0, 51)), 1),
        (retrieved((32, 77)), 1),  # the service is also named after the signature
        (retrieved((0, 31)), 0),  # the signature is missing
        (retrieved((0, 51), patient_id="cbp_2"), 0),
    ],
)
def test_the_scorer_judges_a_question(item: RetrievedItem, recall: int) -> None:
    label = questions()["cbq_1"].label
    run = execution(
        task=Task.RETRIEVAL,
        output=None,
        draft=None,
        case_id=label.case_id,
        query_id=label.query_id,
        split=label.split,
        retrieved=(item,),
    )
    result, *_ = score_retrieval(run, label, k=10, relevance=Relevance.PASSAGE)
    assert (result.status, result.value) == (ResultStatus.SUCCESS, recall)


def test_a_question_without_an_answer_is_never_a_zero() -> None:
    label = questions()["cbq_5"].label
    assert label.needs == ()
    run = execution(
        task=Task.RETRIEVAL,
        output=None,
        draft=None,
        case_id=label.case_id,
        query_id=label.query_id,
        split=label.split,
        retrieved=(retrieved((0, 51)),),
    )
    results = score_retrieval(run, label, k=10, relevance=Relevance.PASSAGE)
    assert {(r.status, r.value) for r in results} == {(ResultStatus.NOT_APPLICABLE, None)}
