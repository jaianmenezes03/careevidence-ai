"""Run one retrieval variant over the bench questions and compare it with another (ADR-031).

Every metric comes from ``careevidence.evaluation``. This file only runs the searches and
averages scores: queries into cases, cases into clusters, and every cluster weighs the same.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from statistics import fmean, stdev
from time import perf_counter

from careevidence.domain.bench import QueryChannel
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require
from careevidence.evaluation.comparison import Comparison, ComparisonPlan, compare, connected_groups
from careevidence.evaluation.contracts import CandidateExecution, MetricResult, ResultStatus
from careevidence.evaluation.results import mean_by_case
from careevidence.evaluation.scorers.retrieval import QuoteTarget, Relevance, score_retrieval
from careevidence.evaluation.scorers.scope import CaseScope, score_scope
from careevidence.evaluation.scorers.temporal import CaseInstant, score_ranking_dates
from careevidence.evaluation.sources import SourceCatalog
from careevidence.evaluation.statistics import smallest_testable_sample
from careevidence.retrieval.contracts import SearchQuery
from careevidence.retrieval.rerank import DegradationReason
from careevidence.retrieval.scope import PatientSearchScope
from careevidence.retrieval.service import RetrievalService
from tests.contract.fhir_contract import scope_for
from tests.retrieval.evaluation.bench import BenchQuestion
from tests.retrieval.evaluation.executions import BlockPlaces, RunIdentity, evaluated_run

# ``confirmation`` is opened once, by its own command, and never by a comparison of variants.
MEASURED_SPLITS = frozenset({DatasetSplit.TRAIN, DatasetSplit.SELECTION})
PRIMARY = "ndcg@10"
# The target of G-RETRIEVAL counts the right source version. All the others count the passage.
GATE_RECALL = "source_recall@10"
RECALL, POOL_CEILING, MRR = "recall@10", "recall@50", "mrr"
METRICS = (PRIMARY, RECALL, "recall@8", POOL_CEILING, MRR, GATE_RECALL)
DESCRIPTIVE_PLAN = ComparisonPlan(
    minimum_clusters=smallest_testable_sample(alpha=0.05), comparisons=1, seed=31
)


@dataclass(frozen=True, slots=True)
class Answer:
    """What one variant did with one question."""

    question: BenchQuestion
    scores: Mapping[str, MetricResult]
    is_safe: bool
    degraded: DegradationReason | None
    latency_ms: float


@dataclass(frozen=True, slots=True)
class VariantRun:
    """Every answer of one variant."""

    name: str
    answers: tuple[Answer, ...]

    @property
    def unsafe(self) -> int:
        """Count the answers with a source of another scope, or not visible at the date."""
        return sum(not answer.is_safe for answer in self.answers)

    @property
    def degraded_share(self) -> float:
        return sum(answer.degraded is not None for answer in self.answers) / len(self.answers)


@dataclass(frozen=True, slots=True)
class Slice:
    """Means of both sides over the same questions. It is descriptive and proves nothing."""

    name: str
    queries: int
    clusters: int
    baseline: float
    challenger: float

    @property
    def gain(self) -> float:
        return self.challenger - self.baseline


@dataclass(frozen=True, slots=True)
class PairedReport:
    """A challenger against its baseline, over the primary questions. Never one number alone."""

    baseline: str
    challenger: str
    comparisons: Mapping[str, Comparison]
    means: Mapping[str, tuple[float, float]]
    spread: float
    categories: tuple[Slice, ...]
    slices: tuple[Slice, ...]
    wordings: tuple[Slice, ...]
    unsafe: int
    degraded_share: float

    def gain(self, metric: str) -> float:
        baseline, challenger = self.means[metric]
        return challenger - baseline


def measure(
    service: RetrievalService[PatientSearchScope],
    questions: Iterable[BenchQuestion],
    run: RunIdentity,
    *,
    sources: SourceCatalog,
    block_places: BlockPlaces,
    clock: Callable[[], float] = perf_counter,
) -> VariantRun:
    """Ask every text question alone. A failed search stops the run, so no score hides it.

    Structured evidence is read from FHIR and never searched, so its questions are left out.
    """
    asked = [item for item in questions if item.query.channel is QueryChannel.TEXT]
    require(bool(asked), "There is no text question to measure.")
    require(
        all(item.case.split in MEASURED_SPLITS for item in asked),
        "Only train and selection can be measured here.",
    )
    answers = []
    for item in asked:
        case, text = item.case, item.query.text
        patient = scope_for(case.patient_id, case.tenant_id)
        started = clock()
        result = service.retrieve(
            PatientSearchScope(patient, case.as_of),
            text,
            {"query": SearchQuery(text)},
            patient=patient,
        )
        elapsed = (clock() - started) * 1000
        found = evaluated_run(
            result,
            item.label,
            replace(run, execution_id=f"{run.execution_id}/{item.query.query_id}"),
            patient=patient,
            block_places=block_places,
            latency_ms=elapsed,
        )
        answers.append(
            Answer(
                item,
                _scores(found.execution, item),
                _is_safe(found.execution, item, sources),
                found.degraded,
                elapsed,
            )
        )
    return VariantRun(run.candidate.candidate_id, tuple(answers))


def _scores(execution: CandidateExecution, item: BenchQuestion) -> dict[str, MetricResult]:
    passage = Relevance.PASSAGE
    recall, rank, ndcg = score_retrieval(execution, item.label, k=10, relevance=passage)
    context, *_ = score_retrieval(execution, item.label, k=8, relevance=passage)
    pool, *_ = score_retrieval(execution, item.label, k=50, relevance=passage)
    source, *_ = score_retrieval(execution, item.label, k=10, relevance=Relevance.SOURCE_VERSION)
    scores = dict(zip(METRICS, (ndcg, recall, context, pool, rank, source), strict=True))
    wanted = ResultStatus.SUCCESS if item.query.answerable else ResultStatus.NOT_APPLICABLE
    # A gap here is a fault of this code or of the bench, and never a bad ranking.
    require(all(s.status is wanted for s in scores.values()), "A question has no usable score.")
    return scores


def _is_safe(execution: CandidateExecution, item: BenchQuestion, sources: SourceCatalog) -> bool:
    """Ask the scorers of H6, which know the owner and the dates from the corpus."""
    checks = (
        score_scope(execution, CaseScope.from_oracle(item.case), sources),
        score_ranking_dates(execution, CaseInstant.from_oracle(item.case), (), sources),
    )
    return all(c.status is ResultStatus.NOT_APPLICABLE or c.value == 1 for c in checks)


def pair(
    baseline: VariantRun, challenger: VariantRun, *, document_types: Mapping[FhirReference, str]
) -> PairedReport:
    """Compare two runs over the same questions, with everything that ADR-031 asks beside nDCG."""
    before, after = _by_query(baseline), _by_query(challenger)
    require(before.keys() == after.keys(), "The variants answered different questions.")
    primary = [name for name, answer in before.items() if answer.question.is_primary]
    require(bool(primary), "There is no primary question to compare.")
    cases = {a.question.case.case_id: a.question.case for a in before.values()}
    clusters = connected_groups(cases.values())
    old, new = [before[name] for name in primary], [after[name] for name in primary]
    gains = [
        challenger_mean - baseline_mean
        for baseline_mean, challenger_mean in zip(
            _cluster_means(old, PRIMARY, clusters),
            _cluster_means(new, PRIMARY, clusters),
            strict=True,
        )
    ]

    def group(
        names_of: Callable[[BenchQuestion], Iterable[str]], among: Iterable[str]
    ) -> tuple[Slice, ...]:
        found: dict[str, list[str]] = defaultdict(list)
        for query in among:
            for name in names_of(before[query].question):
                found[name].append(query)
        return tuple(
            _slice(
                name, [before[q] for q in found[name]], [after[q] for q in found[name]], clusters
            )
            for name in sorted(found)
        )

    answerable = [name for name, answer in before.items() if answer.question.query.answerable]
    return PairedReport(
        baseline=baseline.name,
        challenger=challenger.name,
        comparisons={
            metric: compare(
                [a.scores[metric] for a in old],
                [a.scores[metric] for a in new],
                clusters,
                DESCRIPTIVE_PLAN,
            )
            for metric in METRICS
        },
        means={
            metric: (
                fmean(_cluster_means(old, metric, clusters)),
                fmean(_cluster_means(new, metric, clusters)),
            )
            for metric in METRICS
        },
        spread=stdev(gains) if len(gains) > 1 else 0.0,
        categories=group(lambda item: _gold_types(item, document_types), primary),
        slices=group(lambda item: item.case.slice_tags, primary),
        wordings=group(lambda item: (item.query.wording.value,), answerable),
        unsafe=challenger.unsafe,
        degraded_share=challenger.degraded_share,
    )


def _by_query(run: VariantRun) -> dict[str, Answer]:
    found = {answer.question.query.query_id: answer for answer in run.answers}
    require(len(found) == len(run.answers), "A variant answered a question twice.")
    return found


def _slice(
    name: str, old: Sequence[Answer], new: Sequence[Answer], clusters: Mapping[str, str]
) -> Slice:
    before, after = (_cluster_means(side, PRIMARY, clusters) for side in (old, new))
    return Slice(name, len(old), len(before), fmean(before), fmean(after))


def _cluster_means(
    answers: Iterable[Answer], metric: str, clusters: Mapping[str, str]
) -> list[float]:
    """Average in the order of ADR-037, the one that ``compare`` uses."""
    by_case = mean_by_case(
        (a.question.case.case_id, a.question.query.query_id, value)
        for a in answers
        if (value := a.scores[metric].value) is not None
    )
    by_cluster: dict[str, list[float]] = defaultdict(list)
    for case_id, value in by_case.items():
        by_cluster[clusters[case_id]].append(value)
    return [fmean(by_cluster[name]) for name in sorted(by_cluster)]


def _gold_types(item: BenchQuestion, document_types: Mapping[FhirReference, str]) -> set[str]:
    """Name the document types that can answer the question."""
    return {
        document_types[FhirReference.parse(target.source.source)]
        for need in item.label.needs
        for alternative in need.alternatives
        for target in alternative
        if isinstance(target, QuoteTarget)
    }
