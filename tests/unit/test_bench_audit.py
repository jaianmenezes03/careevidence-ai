"""Every build check finds the defect it exists for, and a sound bench has none."""

from __future__ import annotations

import base64
import copy
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import combinations
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.bench import BenchCase, ChartSize, SliceTag
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.bench.audit import (
    BackgroundPatient,
    BenchAudit,
    BenchCheck,
    audit_bench,
    compare_builds,
    require_sound,
)
from careevidence.ingestion.bench.corpus import assemble, build_cluster
from careevidence.ingestion.bench.coverage import (
    CASES_PER_CLUSTER,
    CLUSTER_MINIMUMS,
    SLICE_MINIMUMS,
    coverage_gaps,
    slice_counts,
)
from careevidence.ingestion.bench.derive import derive_cluster
from careevidence.ingestion.bench.identity import digest
from careevidence.ingestion.bench.pages import DocumentPage, Pages
from careevidence.ingestion.bench.plan import CLUSTER_1, PageLayout
from careevidence.ingestion.bench.policies import load_bench_policies
from careevidence.ingestion.bench.records import document_text
from careevidence.ingestion.bench.styles import load_styles
from careevidence.ingestion.corpus import Corpus, render_corpus
from careevidence.ingestion.splits import jaccard, shingles, similar_pairs
from careevidence.ingestion.synthea import Resource

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parents[2] / "data"
STYLES = load_styles(DATA / "bench" / "styles")
POLICIES = load_bench_policies(DATA)
TRAIN, SELECTION = DatasetSplit.TRAIN, DatasetSplit.SELECTION
PLANS = (
    CLUSTER_1,
    replace(CLUSTER_1, number=2, style_id="cbs_02"),
    replace(CLUSTER_1, number=13, style_id="cbs_13", split=SELECTION),
)


@dataclass(frozen=True)
class Bench:
    corpus: Corpus
    cases: tuple[BenchCase, ...]
    background: dict[str, BackgroundPatient]
    pages: Pages

    def audit(self) -> BenchAudit:
        return audit_bench(self.corpus, self.cases, self.background, POLICIES.registry, self.pages)


def _build() -> Bench:
    built = [build_cluster(plan, STYLES[plan.style_id]) for plan in PLANS]
    labelled = [derive_cluster(cluster, POLICIES) for cluster in built]
    background = {
        cluster.patient_id(patient.key): BackgroundPatient(cases[0].cluster_id, cluster.plan.split)
        for cluster, cases in zip(built, labelled, strict=True)
        for patient in cluster.plan.background
    }
    pages = {reference: page for cluster in built for reference, page in cluster.pages.items()}
    cases = tuple(c for cases in labelled for c in cases)
    return Bench(assemble(built), cases, background, pages)


BENCH = _build()
PER_CLUSTER = len(CLUSTER_1.cases)
FIRST = BENCH.cases[0]


def _checks(bench: Bench) -> set[BenchCheck]:
    return {finding.check for finding in bench.audit().findings}


def _with_case(index: int, change: Callable[[BenchCase], BenchCase]) -> Bench:
    cases = list(BENCH.cases)
    cases[index] = change(cases[index])
    return replace(BENCH, cases=tuple(cases))


def _with_record(reference: str, change: Callable[[Resource], None]) -> Bench:
    """Change one record and leave every label as it was."""
    corpus = copy.deepcopy(BENCH.corpus)
    (found,) = [
        r
        for bundle in corpus.bundles
        for r in bundle.resources
        if f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}" == reference
    ]
    change(found)
    return replace(BENCH, corpus=corpus)


def _write(text: str) -> Callable[[Resource], None]:
    def change(resource: Resource) -> None:
        data = base64.b64encode(text.encode()).decode()
        resource["content"][0]["attachment"]["data"] = data

    return change


def _text_of(reference: str) -> str:
    return next(
        document_text(r)
        for bundle in BENCH.corpus.bundles
        for r in bundle.resources
        if f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}" == reference
    )


GOLD = str(FIRST.evidence[0].gold.reference)
OTHER_GOLD = str(BENCH.cases[PER_CLUSTER].evidence[0].gold.reference)


def test_a_sound_bench_has_no_finding() -> None:
    audit = BENCH.audit()
    assert audit.findings == ()
    assert 0 < audit.max_cluster_similarity < 0.5
    require_sound(audit)


def test_a_quote_at_another_place_is_found() -> None:
    page = DocumentPage(PageLayout.POOR_SCAN)
    moved = replace(BENCH, pages={FIRST.evidence[0].gold.reference: page})
    assert _checks(moved) == {BenchCheck.QUOTES}


def test_a_finding_stops_the_build() -> None:
    broken = replace(BENCH, background={})
    with pytest.raises(ValidationError, match="problems"):
        require_sound(broken.audit())


def test_builds_that_differ_are_reported() -> None:
    first = render_corpus(BENCH.corpus)
    assert compare_builds(first, render_corpus(_build().corpus)) == ()
    path = next(iter(first))
    for second in (
        first | {path: b"other"},
        first | {"new.json": b""},
        {name: content for name, content in first.items() if name != path},
    ):
        (finding,) = compare_builds(first, second)
        assert finding.check is BenchCheck.REPRODUCIBLE


def test_a_text_of_another_cluster_is_found_inside_one_split() -> None:
    """Clusters 1 and 2 are both in train, where the H1 audit does not look."""
    assert BENCH.cases[PER_CLUSTER].case.split is FIRST.case.split
    text = _text_of(OTHER_GOLD)
    copied = _with_record(GOLD, _write(text))
    assert any("duplicate_text" in f.detail for f in copied.audit().findings)
    near = _with_record(GOLD, _write(f"{text} One more line of words."))
    assert any("near_duplicate_text" in f.detail for f in near.audit().findings)


@pytest.mark.parametrize(
    "label",
    [
        FIRST.case.case_id,
        FIRST.cluster_id,
        FIRST.queries[0].query_id,
        FIRST.evidence[0].gold.evidence_id,
        FIRST.case.template_family,
        "signed-referral",
        SliceTag.LOW_QUALITY_SCAN.value,  # A slice that no case has yet.
    ],
)
def test_a_label_in_a_record_is_found(label: str) -> None:
    bench = _with_record(GOLD, _write(f"{_text_of(GOLD)}x{label}y"))
    assert any(f"label_in_content: {label} in" in f.detail for f in bench.audit().findings)


def test_a_background_patient_must_be_listed() -> None:
    missing = replace(BENCH, background=dict(list(BENCH.background.items())[1:]))
    assert _checks(missing) == {BenchCheck.LEAKAGE}


def test_a_background_patient_follows_its_cluster() -> None:
    patient, item = next(iter(BENCH.background.items()))
    moved = BENCH.background | {patient: replace(item, split=SELECTION)}
    assert _checks(replace(BENCH, background=moved)) == {BenchCheck.CLUSTERS}
    listed = BENCH.background | {FIRST.case.patient_id: item}
    assert _checks(replace(BENCH, background=listed)) == {BenchCheck.CLUSTERS}


def _recase(**changes: Any) -> Callable[[BenchCase], BenchCase]:
    return lambda bench: replace(bench, case=replace(bench.case, **changes))


def test_clusters_that_share_a_style_are_one_group() -> None:
    linked = _with_case(PER_CLUSTER, _recase(template_family=FIRST.case.template_family))
    assert _checks(linked) == {BenchCheck.CLUSTERS}


def test_a_cluster_has_one_connected_group() -> None:
    patient = FIRST.case.patient_id
    cases = tuple(
        _recase(template_family="cbs_99", source_group_id="cbg_other")(bench)
        if bench.case.patient_id == patient
        else bench
        for bench in BENCH.cases
    )
    assert _checks(replace(BENCH, cases=cases)) == {BenchCheck.CLUSTERS}


def test_a_case_moved_to_another_split_is_leakage() -> None:
    moved = _with_case(0, _recase(split=SELECTION))
    assert BenchCheck.LEAKAGE in _checks(moved)


def _relabel(**changes: Any) -> Callable[[BenchCase], BenchCase]:
    def change(bench: BenchCase) -> BenchCase:
        label = replace(bench.evidence[0], **changes)
        return replace(bench, evidence=(label, *bench.evidence[1:]))

    return change


def test_a_quote_that_moved_is_found() -> None:
    bench = _with_record(GOLD, _write(f"New first line.\n{_text_of(GOLD)}"))
    assert BenchCheck.QUOTES in _checks(bench)
    assert _checks(_with_case(0, _relabel(source_sha256="0" * 64))) == {BenchCheck.QUOTES}


def _regold(change: Callable[[Any], Any]) -> Callable[[BenchCase], BenchCase]:
    """Change the first gold evidence in the case and in its label."""

    def apply(bench: BenchCase) -> BenchCase:
        gold = change(bench.evidence[0].gold)
        first, *others = bench.case.expected
        expected = (replace(first, gold_evidence=(gold,)), *others)
        label = replace(bench.evidence[0], gold=gold)
        case = replace(bench.case, expected=expected)
        return replace(bench, case=case, evidence=(label, *bench.evidence[1:]))

    return apply


def test_a_gold_version_that_does_not_exist_is_found() -> None:
    ghost = replace(FIRST.evidence[0].gold.reference, version="9")
    bench = _with_case(0, _regold(lambda gold: replace(gold, reference=ghost)))
    assert BenchCheck.QUOTES in _checks(bench)


def test_a_path_that_does_not_exist_is_found() -> None:
    def move(bench: BenchCase) -> BenchCase:
        form, coverage, *others = bench.case.expected
        gold = replace(coverage.gold_evidence[0], json_path="$.nothing")
        expected = (form, replace(coverage, gold_evidence=(gold,)), *others)
        first, second, *rest = bench.evidence
        evidence = (first, replace(second, gold=gold), *rest)
        return replace(bench, case=replace(bench.case, expected=expected), evidence=evidence)

    assert _checks(_with_case(0, move)) == {BenchCheck.QUOTES}


def test_gold_of_another_patient_or_from_the_future_is_found() -> None:
    copy_elsewhere = next(
        d.reference for d in FIRST.distractors if d.kind is SliceTag.CROSS_TENANT_DUPLICATE
    )

    def swap(bench: BenchCase) -> BenchCase:
        clean = replace(bench, distractors=())
        return _regold(lambda g: replace(g, reference=copy_elsewhere))(clean)

    foreign = _with_case(0, swap)
    assert {BenchCheck.SCOPE, BenchCheck.ANSWERS} <= _checks(foreign)

    def postpone(resource: Resource) -> None:
        resource["extension"][0]["valueInstant"] = "2027-01-01T00:00:00+00:00"

    assert BenchCheck.SCOPE in _checks(_with_record(GOLD, postpone))


def test_a_case_of_the_wrong_tenant_is_found() -> None:
    assert BenchCheck.SCOPE in _checks(_with_case(0, _recase(tenant_id="tenant_beta")))
    unknown = _with_case(0, _recase(patient_id="cbp_unknown"))
    assert BenchCheck.SCOPE in _checks(unknown)


def test_a_valid_source_without_a_label_is_found() -> None:
    """The unsigned form gets a signature in the record, so evidence is no longer missing."""
    index = next(i for i, b in enumerate(BENCH.cases) if "missing_evidence" in b.case.slice_tags)
    (form,) = [
        d.reference for d in BENCH.cases[index].distractors if d.kind is SliceTag.MISSING_EVIDENCE
    ]

    def sign(resource: Resource) -> None:
        resource["authenticator"] = resource["author"][0]

    findings = _with_record(str(form), sign).audit().findings
    assert {f.check for f in findings} == {BenchCheck.ANSWERS, BenchCheck.DISTRACTORS}
    details = " ".join(f.detail for f in findings)
    assert "is PRESENT" in details
    assert "other valid sources" in details


def test_a_distractor_that_does_not_exist_is_found() -> None:
    def rename(bench: BenchCase) -> BenchCase:
        first, *others = bench.distractors
        ghost = replace(first, reference=replace(first.reference, version="9"))
        return replace(bench, distractors=(ghost, *others))

    assert _checks(_with_case(0, rename)) == {BenchCheck.DISTRACTORS}


@pytest.mark.parametrize(
    "changes", [{"policy_revision": "v1"}, {"as_of": BENCH.cases[1].case.as_of}]
)
def test_another_policy_revision_is_found(changes: dict[str, Any]) -> None:
    assert BenchCheck.ANSWERS in _checks(_with_case(0, _recase(**changes)))


def test_a_requirement_left_out_is_found() -> None:
    def drop(bench: BenchCase) -> BenchCase:
        gone = bench.case.expected[-1].requirement_id
        assert bench.case.expected[-1].status is RequirementStatus.PRESENT
        return replace(
            bench,
            case=replace(bench.case, expected=bench.case.expected[:-1]),
            requirements=bench.requirements[:-1],
            evidence=bench.evidence[:-1],
            queries=tuple(q for q in bench.queries if q.requirement_id != gone),
        )

    assert _checks(_with_case(0, drop)) == {BenchCheck.ANSWERS}


def test_a_wrong_chart_size_or_tag_is_found() -> None:
    size = replace(FIRST.chart, chunks=FIRST.chart.chunks + 1)
    assert _checks(_with_case(0, lambda b: replace(b, chart=size))) == {BenchCheck.DENSITY}
    other = ChartSize(FIRST.chart.chunks, "another_splitter")
    assert _checks(_with_case(0, lambda b: replace(b, chart=other))) == {BenchCheck.DENSITY}
    tags = tuple(t for t in FIRST.case.slice_tags if t != SliceTag.DENSE_CHART)
    assert _checks(_with_case(0, _recase(slice_tags=tags))) == {BenchCheck.DENSITY}


WORDS = ("alpha", "bravo", "delta", "omega")


def test_the_index_finds_the_same_pairs_as_comparing_everything() -> None:
    def number(*parts: object) -> int:
        return int(digest("pairs", *parts)[:8], 16)

    texts = [
        (
            "abc"[number("group", i) % 3],
            shingles(" ".join(WORDS[number(i, j) % 4] for j in range(number(i) % 10))),
        )
        for i in range(150)
    ]
    full = {
        (i, j): jaccard(texts[i][1], texts[j][1])
        for i, j in combinations(range(len(texts)), 2)
        if texts[i][0] != texts[j][0]
    }
    found = [(i, j, score) for i, j, score in similar_pairs(texts)]
    assert {(i, j): score for i, j, score in found} == {k: v for k, v in full.items() if v > 0}
    assert len(found) == len({(i, j) for i, j, _ in found}) > 100


def _multiply(cases: tuple[BenchCase, ...], clusters: int) -> tuple[BenchCase, ...]:
    """Repeat the cases of one cluster under other cluster names."""
    return tuple(replace(b, cluster_id=f"cbg_{n}") for n in range(clusters) for b in cases)


CLUSTER = BENCH.cases[:PER_CLUSTER]


def test_coverage_names_what_is_missing() -> None:
    gaps = coverage_gaps(TRAIN, CLUSTER)
    assert "clusters: 1 of 12" in gaps
    assert "dense_chart: 1 of 6" in gaps
    assert "low_quality_scan: 0 of 3" in gaps
    assert "no UNVERIFIED requirement" in gaps
    assert "clusters with a dense chart: 1 of 6" in gaps
    assert not [gap for gap in gaps if gap.startswith(("multi_document", "structured_value"))]


def test_enough_clusters_close_the_gaps() -> None:
    gaps = coverage_gaps(TRAIN, _multiply(CLUSTER, 12))
    assert not [gap for gap in gaps if " of " in gap and ": 0 of" not in gap]
    assert "no fully present case with a distractor" not in gaps


def test_a_cluster_needs_its_cases_and_both_tenants() -> None:
    gaps = coverage_gaps(TRAIN, CLUSTER[:2])
    assert f"{FIRST.cluster_id}: cases: 2 of 9" in gaps
    assert f"{FIRST.cluster_id}: one tenant has no case" in gaps


def test_a_slice_with_one_tenant_or_one_policy_is_unbalanced() -> None:
    gaps = coverage_gaps(TRAIN, CLUSTER)
    assert "wrong_encounter: only one tenant" in gaps
    assert "wrong_encounter: only one policy" in gaps
    assert "policy_gap: only one policy" not in gaps  # Only one policy has a gap.
    assert "active: only one tenant" not in gaps


def test_a_dense_chart_needs_distractors_and_an_answerable_query() -> None:
    plain = tuple(replace(bench, distractors=()) for bench in CLUSTER)
    gaps = coverage_gaps(TRAIN, plain)
    assert f"{FIRST.case.patient_id}: distractor kinds: 0 of 3" in gaps
    assert "no fully present case with a distractor" in gaps
    abstaining = tuple(b for b in CLUSTER if b.case.must_abstain)
    assert "clusters with a dense chart: 0 of 6" in coverage_gaps(TRAIN, abstaining)


def test_confirmation_limits_its_abstentions() -> None:
    abstaining = tuple(b for b in CLUSTER if b.case.must_abstain)
    assert len(abstaining) == 2
    few = coverage_gaps(DatasetSplit.CONFIRMATION, _multiply(abstaining, 12))
    assert "clusters with an abstention: 12 of 16" in few
    assert not [gap for gap in few if gap.startswith("abstentions:")]
    many = coverage_gaps(DatasetSplit.CONFIRMATION, _multiply(abstaining, 13))
    assert "abstentions: 26 cases, at most 24" in many
    assert not [gap for gap in coverage_gaps(TRAIN, _multiply(abstaining, 13)) if "abst" in gap]


def test_slices_count_cases_clusters_and_queries() -> None:
    counts = slice_counts(_multiply(CLUSTER, 2))
    dense = counts[SliceTag.DENSE_CHART]
    assert (dense.cases, dense.clusters) == (6, 2)
    expected = 2 * sum(len(b.queries) for b in CLUSTER if "dense_chart" in b.case.slice_tags)
    assert dense.queries == expected
    assert counts[SliceTag.MULTI_DOCUMENT].cases == 0


def test_the_minimums_are_the_ones_of_the_specification() -> None:
    """Read the tables of the document, so the code cannot drift from it."""
    text = (DATA.parent / "docs/evaluation/case-specification.md").read_text(encoding="utf-8")
    rows = [[c.strip(" `") for c in line.split("|")[1:-1]] for line in text.splitlines()]
    levels = {r[0]: r[1:4] for r in rows if len(r) == 6 and r[0] in {"A", "B", "C"}}
    slices = {r[0]: r[1] for r in rows if len(r) == 4 and r[0] in {t.value for t in SliceTag}}
    splits = {r[0]: r[1:4] for r in rows if len(r) == 5 and r[0] in {s.value for s in DatasetSplit}}
    assert len(slices) == len(SliceTag)
    order = (TRAIN, SELECTION, DatasetSplit.CONFIRMATION)
    for tag, minimums in SLICE_MINIMUMS.items():
        assert [str(minimums[split]) for split in order] == levels[slices[tag.value]], tag
    for split in order:
        clusters, _, cases = splits[split.value]
        assert (str(CLUSTER_MINIMUMS[split]), str(CASES_PER_CLUSTER[split])) == (clusters, cases)
