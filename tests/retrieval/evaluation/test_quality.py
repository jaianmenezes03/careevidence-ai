"""Measuring a variant, comparing two and choosing one. The world is written by hand."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from careevidence.domain.bench import BenchQuery, QueryChannel, QueryWording
from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.comparison import Estimate
from careevidence.evaluation.contracts import CandidateManifest, Origin, ResultStatus
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    QuoteTarget,
    RelevanceLabel,
    SourceTarget,
)
from careevidence.evaluation.sources import FhirContent, Owner, Source, SourceCatalog
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.ports import RerankerTimeoutError
from careevidence.retrieval.rerank import DegradationReason
from careevidence.retrieval.scope import PatientSearchScope, PatientSource
from careevidence.retrieval.service import RetrievalService
from tests.retrieval.builders import ExactRetriever, indexed, pointer, sha
from tests.retrieval.evaluation.bench import BenchQuestion
from tests.retrieval.evaluation.executions import RunIdentity
from tests.retrieval.evaluation.quality import (
    GATE_RECALL,
    METRICS,
    MRR,
    POOL_CEILING,
    PRIMARY,
    RECALL,
    PairedReport,
    VariantRun,
    measure,
    pair,
)
from tests.retrieval.evaluation.selection import Challenger, Choice, Operation, Refusal, choose

NOW = datetime(2026, 6, 1, tzinfo=UTC)
QUERY = "signed therapy form"
GOLD = "the form of the therapy was signed by the doctor"
DECOY = "signed therapy form template"  # it shares more of the query than the gold text
CLUSTERS = 8
CONFIG = sha("config")


def source_of(cluster: int, name: str) -> PatientSource:
    kind = "note" if cluster % 2 else "letter"
    where = pointer(f"{name}.{cluster}", 1, NOW, NOW)
    return PatientSource("tenant_a", f"patient_{cluster}", where, kind)


ITEMS = [
    indexed(f"{name}_{cluster}", source_of(cluster, name), text)
    for cluster in range(CLUSTERS)
    for name, text in (("gold", GOLD), ("decoy", DECOY))
]
TYPES = {
    item.source.pointer.reference: item.source.document_type
    for item in ITEMS
    if isinstance(item.source, PatientSource)
}
PLACES = {reference: {"block_1": 0} for reference in TYPES}


def catalog(owner: Owner | None = None, recorded_at: datetime | None = None) -> SourceCatalog:
    sources = []
    for item in ITEMS:
        assert isinstance(item.source, PatientSource)
        found = item.source.pointer
        source = Source(
            found.reference.resource_id.replace(".", "_"),
            "1",
            found.content_sha256,
            owner or Owner(item.source.tenant_id, item.source.patient_id),
            FhirContent(found.reference, {}),
            recorded_at or found.recorded_at,
            found.effective_at,
        )
        sources.append(source)
    return SourceCatalog(sources)


def question(
    cluster: int,
    *,
    answerable: bool = True,
    wording: QueryWording = QueryWording.DESCRIPTION,
    channel: QueryChannel = QueryChannel.TEXT,
    split: DatasetSplit = DatasetSplit.SELECTION,
) -> BenchQuestion:
    patient, case_id = f"patient_{cluster}", f"case_{cluster}"
    query_id = f"q_{cluster}_{wording}_{channel}_{answerable}".lower()
    case = OracleCase(
        case_id=case_id,
        tenant_id="tenant_a",
        patient_id=patient,
        request_id=f"request_{cluster}",
        policy_id="policy",
        policy_revision="v1",
        as_of=NOW + timedelta(days=1),
        template_family=f"style_{cluster}",
        source_group_id=f"group_{cluster}",
        split=split,
        expected=(),
        slice_tags=("dense_chart",) if cluster < 2 else (),
    )
    reference = source_of(cluster, "gold").pointer.reference
    quote = QuoteTarget(SourceTarget(str(reference), "tenant_a", patient), ((0, len(GOLD)),))
    needs = (EvidenceNeed("form", (frozenset({quote}),)),) if answerable else ()
    return BenchQuestion(
        case,
        f"group_{cluster}",
        BenchQuery(query_id, "form", QUERY, wording, channel, answerable),
        RelevanceLabel(case_id, split, needs, query_id),
    )


QUESTIONS = [question(cluster) for cluster in range(CLUSTERS)]


class Reranker:
    """Puts the gold text first, or fails."""

    model_id = "good@1"
    timeout_seconds = 1.0

    def __init__(self, *, fails: bool = False) -> None:
        self._fails = fails

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        if self._fails:
            raise RerankerTimeoutError
        return tuple(float(passage == GOLD) for passage in passages)


def run(
    reranker: Reranker | None = None,
    questions: Sequence[BenchQuestion] = QUESTIONS,
    *,
    items: Sequence[IndexedChunk] = ITEMS,
    sources: SourceCatalog | None = None,
) -> VariantRun:
    engine: ExactRetriever[PatientSearchScope] = ExactRetriever(items)
    candidate = CandidateManifest(
        candidate_id="base" if reranker is None else "good",
        code_sha="0" * 40,
        config_sha256=CONFIG,
        index_revision="test_1",
        reranker_revision=None if reranker is None else reranker.model_id,
    )
    ticks = iter(range(10_000))
    return measure(
        RetrievalService(engine, engine, reranker=reranker, config_sha256=CONFIG),
        questions,
        RunIdentity(Origin.SIMULATED, "hand", candidate, "run"),
        sources=sources or catalog(),
        block_places=PLACES,
        clock=lambda: next(ticks) / 100,
    )


def report(challenger: VariantRun | None = None) -> PairedReport:
    return pair(run(), challenger or run(Reranker()), document_types=TYPES)


def values(found: VariantRun, metric: str) -> set[float | None]:
    return {answer.scores[metric].value for answer in found.answers}


def test_the_scores_come_from_the_place_of_the_passage() -> None:
    before, after = run(), run(Reranker())
    assert values(before, MRR) == {0.5}
    assert [round(value or 0, 4) for value in values(before, PRIMARY)] == [0.6309]
    assert values(after, PRIMARY) == values(after, MRR) == {1}
    assert values(before, RECALL) == values(before, GATE_RECALL) == {1}
    assert {round(answer.latency_ms, 6) for answer in before.answers} == {10}


@pytest.mark.parametrize(("place", "found_in"), [(8, (1, 1, 1)), (9, (0, 1, 1)), (11, (0, 0, 1))])
def test_each_recall_stops_at_its_own_place(place: int, found_in: tuple[int, ...]) -> None:
    more = [
        indexed(f"decoy_{cluster}_{number}", source_of(cluster, "decoy"), DECOY)
        for cluster in range(CLUSTERS)
        for number in range(place - 2)
    ]
    found = run(items=[*ITEMS, *more])
    assert values(found, MRR) == {1 / place}
    recalls = ("recall@8", RECALL, POOL_CEILING)
    assert [values(found, metric) for metric in recalls] == [{value} for value in found_in]


def test_a_chunk_of_the_right_source_without_the_passage_counts_only_for_the_gate() -> None:
    part = [replace(i, chunk=indexed(i.chunk.chunk_id, i.source, GOLD[:20]).chunk) for i in ITEMS]
    found = run(items=part)
    assert (values(found, RECALL), values(found, GATE_RECALL)) == ({0}, {1})


def test_structured_questions_are_not_searched_and_the_others_without_answer_have_no_score() -> (
    None
):
    extra = [question(0, channel=QueryChannel.STRUCTURED), question(1, answerable=False)]
    found = run(questions=[*QUESTIONS, *extra])
    assert len(found.answers) == CLUSTERS + 1
    last = found.answers[-1].scores
    assert {score.status for score in last.values()} == {ResultStatus.NOT_APPLICABLE}
    same = pair(found, replace(run(Reranker(), [*QUESTIONS, *extra])), document_types=TYPES)
    assert same.means == report().means


@pytest.mark.parametrize("split", [DatasetSplit.CONFIRMATION, DatasetSplit.TEST])
def test_a_closed_split_is_refused(split: DatasetSplit) -> None:
    with pytest.raises(ValidationError, match="Only train and selection"):
        run(questions=[*QUESTIONS, question(0, split=split)])


def test_no_text_question_is_refused() -> None:
    with pytest.raises(ValidationError, match="no text question"):
        run(questions=[question(0, channel=QueryChannel.STRUCTURED)])


def test_a_chunk_without_a_known_place_stops_the_run() -> None:
    moved = [
        replace(i, chunk=replace(i.chunk, sources=(replace(i.chunk.sources[0], block_id="other"),)))
        for i in ITEMS
    ]
    with pytest.raises(ValidationError, match="no usable score"):
        run(items=moved)


@pytest.mark.parametrize(
    "sources",
    [
        catalog(owner=Owner("tenant_a", "patient_other")),
        catalog(owner=Owner("tenant_b", "patient_1")),
        catalog(recorded_at=NOW + timedelta(days=9)),
    ],
)
def test_a_wrong_owner_or_date_in_the_corpus_is_unsafe(sources: SourceCatalog) -> None:
    assert run().unsafe == 0
    found = run(Reranker(), sources=sources)
    assert found.unsafe == CLUSTERS
    assert report(found).unsafe == CLUSTERS


def test_a_degraded_answer_keeps_the_fused_order_and_is_counted() -> None:
    found = run(Reranker(fails=True))
    assert {answer.degraded for answer in found.answers} == {DegradationReason.TIMEOUT}
    assert values(found, PRIMARY) == values(run(), PRIMARY)
    assert (run().degraded_share, report(found).degraded_share) == (0, 1)


def test_a_pair_reports_every_metric_with_its_interval() -> None:
    found = report()
    assert set(found.comparisons) == set(found.means) == set(METRICS)
    outcome = found.comparisons[PRIMARY].outcome
    assert isinstance(outcome, Estimate)
    assert outcome.gain == pytest.approx(found.gain(PRIMARY)) == pytest.approx(1 - 0.6309, abs=1e-4)
    assert found.spread == pytest.approx(0)
    assert [(s.name, s.queries, s.clusters) for s in found.categories] == [
        ("letter", 4, 4),
        ("note", 4, 4),
    ]
    assert [(s.name, s.queries) for s in found.slices] == [("dense_chart", 2)]
    assert found.slices[0].gain == pytest.approx(found.gain(PRIMARY))


def test_only_primary_questions_count_and_clusters_weigh_the_same() -> None:
    other = [question(0, wording=QueryWording.PARAPHRASE)]
    found = pair(
        run(questions=[*QUESTIONS, *other]),
        run(Reranker(), [*QUESTIONS, *other]),
        document_types=TYPES,
    )
    assert found.comparisons[PRIMARY].pairs == CLUSTERS
    assert [(s.name, s.queries) for s in found.wordings] == [
        ("description", CLUSTERS),
        ("paraphrase", 1),
    ]


def test_a_cluster_with_more_cases_does_not_weigh_more() -> None:
    first = question(0)
    twin = replace(
        first,
        case=replace(first.case, case_id="case_twin"),
        query=replace(first.query, query_id="q_twin"),
        label=replace(first.label, case_id="case_twin", query_id="q_twin"),
    )
    asked = [first, twin, question(1)]
    base = run(questions=asked)
    # Only the cluster with one case gets better.
    better = run(Reranker(), asked)
    kept = tuple(
        new
        if new.question.cluster_id == "group_1"
        else replace(
            new,
            scores={
                metric: score.model_copy(
                    update={
                        name: getattr(new.scores[metric], name)
                        for name in ("candidate_id", "candidate_sha256")
                    }
                )
                for metric, score in old.scores.items()
            },
        )
        for old, new in zip(base.answers, better.answers, strict=True)
    )
    found = pair(base, replace(better, answers=kept), document_types=TYPES)
    assert found.gain(PRIMARY) == pytest.approx((1 - 0.6309) / 2, abs=1e-4)
    assert found.spread == pytest.approx((1 - 0.6309) / 2**0.5, abs=1e-4)


def test_runs_over_other_questions_are_refused() -> None:
    with pytest.raises(ValidationError, match="different questions"):
        pair(run(), run(Reranker(), QUESTIONS[1:]), document_types=TYPES)
    base = run()
    with pytest.raises(ValidationError, match="twice"):
        pair(replace(base, answers=base.answers * 2), run(Reranker()), document_types=TYPES)
    unanswered = [question(0, answerable=False)]
    with pytest.raises(ValidationError, match="no primary"):
        pair(run(questions=unanswered), run(Reranker(), unanswered), document_types=TYPES)


FAST = Operation(depth=50, p95_ms=400, on_cpu=False, compute_ms_per_request=30, peak_memory_mib=900)


def offer(
    name: str,
    gain: float,
    operation: Operation | None = FAST,
    *,
    recall: float = 0.0,
    unsafe: int = 0,
    degraded: float = 0.0,
) -> Challenger:
    means = {metric: (0.6, 0.6) for metric in METRICS}
    means |= {PRIMARY: (0.7, 0.7 + gain), RECALL: (0.8, 0.8 + recall)}
    quality = replace(
        report(), challenger=name, means=means, unsafe=unsafe, degraded_share=degraded
    )
    return Challenger(quality, operation)


def test_a_gain_of_exactly_the_minimum_is_enough() -> None:
    assert choose([offer("a", 0.05)]) == Choice("a", {})
    assert choose([offer("a", 0.049)]) == Choice(None, {"a": Refusal.GAIN_TOO_SMALL})
    assert choose([]) == Choice(None, {})


@pytest.mark.parametrize(
    ("challenger", "reason"),
    [
        (offer("a", 0.3, None), Refusal.NOT_MEASURED),
        (offer("a", 0.3, replace(FAST, p95_ms=1_001)), Refusal.TOO_SLOW),
        (offer("a", 0.3, unsafe=1), Refusal.UNSAFE),
        (offer("a", 0.3, degraded=0.011), Refusal.DEGRADED),
        (offer("a", 0.3, recall=-0.001), Refusal.RECALL_LOSS),
    ],
)
def test_the_gain_never_decides_alone(challenger: Challenger, reason: Refusal) -> None:
    assert choose([challenger, offer("b", 0.06)]) == Choice("b", {"a": reason})


def test_limits_themselves_are_accepted() -> None:
    edge = offer("a", 0.3, replace(FAST, p95_ms=1_000), degraded=0.01)
    assert choose([edge]).model == "a"


def test_among_equals_the_cpu_wins_and_then_the_lowest_latency() -> None:
    best = offer("best", 0.20)
    quick = offer("quick", 0.16, replace(FAST, p95_ms=100))
    cpu = offer("cpu", 0.16, replace(FAST, p95_ms=900, on_cpu=True))
    assert choose([best, quick]).model == "quick"
    assert choose([best, quick, cpu]).model == "cpu"


def test_a_model_the_minimum_gain_below_the_best_is_not_equal_to_it() -> None:
    behind = offer("behind", 0.15, replace(FAST, p95_ms=100, on_cpu=True))
    assert choose([offer("best", 0.20), behind]).model == "best"


def test_models_must_differ_and_share_their_baseline() -> None:
    with pytest.raises(ValidationError, match="twice"):
        choose([offer("a", 0.1), offer("a", 0.2)])
    other = offer("b", 0.1)
    with pytest.raises(ValidationError, match="same baseline"):
        choose([offer("a", 0.1), replace(other, quality=replace(other.quality, baseline="x"))])
