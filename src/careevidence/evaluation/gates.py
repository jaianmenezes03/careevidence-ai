"""Decide whether one candidate passes the release gates (ADR-038).

The decision is a pure function of the policy, the plan and the results. Hard gates come first,
and nothing a quality gate says can change what they decided.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from enum import StrEnum
from statistics import fmean
from typing import Annotated, Literal, Self

from pydantic import (
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CaseSubject,
    Count,
    MetricResult,
    Name,
    Origin,
    Record,
    ResultStatus,
    Sha256,
)
from careevidence.evaluation.gate_policy import (
    Check,
    Gate,
    GatePolicy,
    PolicyStatus,
    Rule,
    Severity,
)
from careevidence.evaluation.identity import canonical_sha256, result_key, set_subject
from careevidence.evaluation.metrics import QUERY_METRICS, SHARED_METRICS, Direction, SubjectKind
from careevidence.evaluation.queries import CountsQueries, QueryFilter, QueryKind
from careevidence.evaluation.results import ResultSet, mean_by_case
from careevidence.evaluation.scorers.outcomes import ENGINE

_PLANNED_FIELDS = ("origin", "dataset_version", "split", "candidate_id", "candidate_sha256")

# A case, and one query of it or none.
type _Unit = tuple[str, str | None]


class EvaluationPlan(Record):
    """What had to run, written before the results, so nothing can go missing unnoticed.

    With ``queries``, the metrics in ``QUERY_METRICS`` are planned by query, the ones in
    ``SHARED_METRICS`` by query and by whole case, and all others by whole case. It names every
    case, also one without queries, so none can be forgotten. Take it from
    ``SplitMembers.planned_queries``, and ``query_kinds`` from the same split. Without the
    kinds, a check that chooses its queries cannot pass.
    """

    schema_version: Literal[1]
    origin: Origin
    dataset_version: Name
    split: DatasetSplit
    candidate_id: Name
    candidate_sha256: Sha256
    cases: Annotated[tuple[Name, ...], Field(min_length=1)]
    seeds: Annotated[tuple[Count, ...], Field(min_length=1)]
    repetitions: Annotated[int, Field(ge=1)]
    queries: dict[Name, tuple[Name, ...]] = Field(default_factory=dict)
    query_kinds: dict[Name, QueryKind] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if len(set(self.cases)) != len(self.cases) or len(set(self.seeds)) != len(self.seeds):
            raise ValueError("a case or a seed is repeated")
        if not self.queries:
            if self.query_kinds:
                raise ValueError("a plan without queries has no kinds")
            return self
        if self.queries.keys() != set(self.cases):
            raise ValueError("a plan with queries names every case, and no other")
        query_ids = [query_id for found in self.queries.values() for query_id in found]
        if not query_ids or len(set(query_ids)) != len(query_ids):
            raise ValueError("a query is repeated, or no case has any")
        if self.query_kinds and self.query_kinds.keys() != set(query_ids):
            raise ValueError("the kinds name every query of the plan, and no other")
        return self

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        """Leave absent fields out, so a plan without them keeps its text and its hash."""
        fields: dict[str, object] = handler(self)
        for name in ("queries", "query_kinds"):
            if not getattr(self, name):
                del fields[name]
        return fields

    def units(self, metric_id: str, chosen: QueryFilter | None = None) -> frozenset[_Unit]:
        """Everything that needs a score of this metric in each run, or only the chosen queries."""
        by_query: frozenset[_Unit] = frozenset(
            (c, query_id)
            for c, found in self.queries.items()
            for query_id in found
            if chosen is None or chosen.accepts(self.query_kinds.get(query_id))
        )
        if self.queries and metric_id in QUERY_METRICS:
            return by_query
        if chosen is not None:
            return frozenset()  # a whole case has no wording and no channel
        whole: frozenset[_Unit] = frozenset((case_id, None) for case_id in self.cases)
        return whole | by_query if metric_id in SHARED_METRICS else whole


class GateStatus(StrEnum):
    PASS = "pass"  # noqa: S105
    FAIL = "fail"
    INCONCLUSIVE = "inconclusive"


class Reason(StrEnum):
    """Why something did not pass."""

    NOT_PERFECT = "not_perfect"
    TARGET_MISSED = "target_missed"
    MISSING_RESULTS = "missing_results"
    UNSCORED_RESULTS = "unscored_results"
    TOO_FEW_SCORES = "too_few_scores"
    NOT_COVERED = "not_covered"
    NO_PLANNED_QUERY = "no_planned_query"


class Blocker(StrEnum):
    """Why no candidate can be approved in this evaluation, whatever its scores."""

    POLICY_NOT_FROZEN = "policy_not_frozen"
    SIMULATED_RESULTS = "simulated_results"
    NOT_THE_RELEASE_SPLIT = "not_the_release_split"


class CheckDecision(CountsQueries):
    """One check with the counts behind it. ``value`` is the mean, also for a hard gate.

    ``imperfect`` names cases, and queries when the metric was planned by query. With
    ``queries``, every number except ``other_scorers`` is about the chosen queries only.
    """

    metric_id: Name
    rule: Rule
    threshold: float | None
    status: GateStatus
    reason: Reason | None
    value: float | None
    planned: Count
    missing: Count
    status_counts: dict[ResultStatus, int]
    other_scorers: Count
    imperfect: tuple[Name, ...]


class GateDecision(Record):
    gate_id: Name
    severity: Severity
    required: bool
    status: GateStatus
    reasons: tuple[Reason, ...]
    checks: tuple[CheckDecision, ...]
    not_covered: tuple[Name, ...]


class Decision(Record):
    """The answer of the gates, with the hash of everything it was based on."""

    schema_version: Literal[1]
    status: GateStatus
    blockers: tuple[Blocker, ...]
    refused_by: tuple[Name, ...]
    undecided: tuple[Name, ...]
    policy_id: Name
    policy_version: int
    policy_status: PolicyStatus
    policy_sha256: Sha256
    plan_sha256: Sha256
    results_sha256: Sha256
    origin: Origin
    dataset_version: Name
    split: DatasetSplit
    candidate_id: Name
    candidate_sha256: Sha256
    gates: tuple[GateDecision, ...]


def decide(policy: GatePolicy, plan: EvaluationPlan, results: Iterable[MetricResult]) -> Decision:
    """Evaluate every gate, hard ones first. Results that do not belong to the plan are refused."""
    scores = ResultSet(results)
    _require_planned(plan, scores)
    _require_one_output_per_run(scores)
    ordered = sorted(policy.gates, key=lambda gate: gate.severity is not Severity.HARD)
    gates = tuple(_decide_gate(gate, plan, scores) for gate in ordered)
    blockers = tuple(_blockers(policy, plan))
    required = [gate for gate in gates if gate.required]
    refused = tuple(gate.gate_id for gate in required if gate.status is GateStatus.FAIL)
    undecided = tuple(gate.gate_id for gate in required if gate.status is GateStatus.INCONCLUSIVE)
    status = GateStatus.PASS
    if refused:
        status = GateStatus.FAIL
    elif undecided or blockers:
        status = GateStatus.INCONCLUSIVE
    ordered_results = sorted(scores, key=result_key)
    return Decision(
        schema_version=1,
        status=status,
        blockers=blockers,
        refused_by=refused,
        undecided=undecided,
        policy_id=policy.policy_id,
        policy_version=policy.version,
        policy_status=policy.status,
        policy_sha256=policy.sha256(),
        plan_sha256=canonical_sha256(plan.model_dump(mode="json")),
        results_sha256=canonical_sha256([r.model_dump(mode="json") for r in ordered_results]),
        origin=plan.origin,
        dataset_version=plan.dataset_version,
        split=plan.split,
        candidate_id=plan.candidate_id,
        candidate_sha256=plan.candidate_sha256,
        gates=gates,
    )


def _blockers(policy: GatePolicy, plan: EvaluationPlan) -> Iterable[Blocker]:
    if policy.status is not PolicyStatus.FROZEN:
        yield Blocker.POLICY_NOT_FROZEN
    if plan.origin is not Origin.MEASURED:
        yield Blocker.SIMULATED_RESULTS
    if plan.split is not policy.release_split:
        yield Blocker.NOT_THE_RELEASE_SPLIT


def _require_planned(plan: EvaluationPlan, scores: ResultSet) -> None:
    """Refuse foreign results aloud: ignoring them could hide a failure."""
    planned_set = set_subject(plan.cases)
    seeds = set(plan.seeds)
    units = {metric_id: plan.units(metric_id) for metric_id in {r.metric_id for r in scores}}
    foreign = sum(
        any(getattr(result, name) != getattr(plan, name) for name in _PLANNED_FIELDS)
        or result.seed not in seeds
        or result.repetition > plan.repetitions
        or (
            # A query must not pass for its case, nor a case for its queries.
            _unit(result.subject) not in units[result.metric_id]
            if isinstance(result.subject, CaseSubject)
            else result.subject != planned_set
        )
        for result in scores
    )
    require(not foreign, f"{foreign} result(s) do not belong to the evaluation plan.")


def _require_one_output_per_run(scores: ResultSet) -> None:
    """Refuse a good score that was taken from another output than the bad one."""
    outputs: dict[tuple[int, int], dict[_Unit, str]] = defaultdict(dict)
    set_outputs: dict[tuple[int, int], str] = {}
    for result in scores:
        if isinstance(result.subject, CaseSubject):
            run = outputs[result.seed, result.repetition]
            known = run.setdefault(_unit(result.subject), result.output_sha256)
            require(known == result.output_sha256, "A case or a query has two outputs for one run.")
    for result in scores:
        if isinstance(result.subject, CaseSubject):
            continue
        # A set is scored on the drafts, and a draft answers a whole case.
        drafts = {
            case_id: output
            for (case_id, query_id), output in outputs[result.seed, result.repetition].items()
            if query_id is None
        }
        known = set_outputs.setdefault((result.seed, result.repetition), result.output_sha256)
        require(known == result.output_sha256, "A set has two outputs for one run.")
        if len(drafts) == result.subject.size:
            expected = canonical_sha256(sorted([case, output] for case, output in drafts.items()))
            require(
                result.output_sha256 == expected,
                "A set was scored on other outputs than its cases.",
            )


def _decide_gate(gate: Gate, plan: EvaluationPlan, scores: ResultSet) -> GateDecision:
    checks = tuple(_decide_check(check, plan, scores) for check in gate.checks)
    reasons = [check.reason for check in checks if check.reason is not None]
    if gate.not_covered:
        reasons.append(Reason.NOT_COVERED)
    status = GateStatus.PASS
    if any(check.status is GateStatus.FAIL for check in checks):
        status = GateStatus.FAIL
    elif reasons:
        status = GateStatus.INCONCLUSIVE
    return GateDecision(
        gate_id=gate.gate_id,
        severity=gate.severity,
        required=gate.required,
        status=status,
        reasons=tuple(dict.fromkeys(reasons)),
        checks=checks,
        not_covered=gate.not_covered,
    )


def _decide_check(check: Check, plan: EvaluationPlan, scores: ResultSet) -> CheckDecision:
    same_metric = [r for r in scores if r.metric_id == check.metric_id]
    pinned = [r for r in same_metric if _is_from(check, r)]
    units = plan.units(check.metric_id, check.queries)
    results = ResultSet(r for r in pinned if check.queries is None or _is_in(units, r))
    runs = len(plan.seeds) * plan.repetitions
    by_case = check.definition.subject is SubjectKind.CASE
    planned = runs * (len(units) if by_case else 1)
    scored = [r for r in results if r.value is not None]
    values = [r.value for r in scored if r.value is not None]
    imperfect = sorted({_unit_id(r) for r in scored if r.value != _best(check)})
    if plan.queries and check.metric_id in QUERY_METRICS | SHARED_METRICS:
        # A case with many queries weighs the same as another.
        values = list(_case_means(scored))
    value = fmean(values) if values else None
    missing = planned - len(results)
    counts = results.status_counts()
    reason: Reason | None = None
    if not planned:
        reason = Reason.NO_PLANNED_QUERY
    elif check.rule is Rule.PERFECT and imperfect:
        # One proven error is enough, even while other results are missing.
        reason = Reason.NOT_PERFECT
    elif missing:
        reason = Reason.MISSING_RESULTS
    elif counts[ResultStatus.ERROR] or counts[ResultStatus.SKIPPED]:
        reason = Reason.UNSCORED_RESULTS
    elif len({_subject_id(r) for r in scored}) < check.minimum_scored:
        reason = Reason.TOO_FEW_SCORES
    elif (
        check.threshold is not None
        and value is not None
        and not _reaches(check, value, check.threshold)
    ):
        reason = Reason.TARGET_MISSED
    return CheckDecision(
        queries=check.queries,
        metric_id=check.metric_id,
        rule=check.rule,
        threshold=check.threshold,
        status=_status_of(reason),
        reason=reason,
        value=value,
        planned=planned,
        missing=missing,
        status_counts=counts,
        other_scorers=len(same_metric) - len(pinned),
        imperfect=tuple(imperfect) if check.rule is Rule.PERFECT else (),
    )


def _is_from(check: Check, result: MetricResult) -> bool:
    """Accept only the pinned scorer. No check can name a judge yet, so a judged score is other."""
    return (
        result.metric_version == check.metric_version
        and result.scorer_engine == ENGINE
        and result.scorer_version == check.scorer_version
        and result.scorer_config_sha256 == canonical_sha256(check.scorer_config)
        and result.judge_model_revision is None
        and result.judge_prompt_sha256 is None
    )


def _unit(subject: CaseSubject) -> _Unit:
    return subject.case_id, subject.query_id


def _is_in(units: frozenset[_Unit], result: MetricResult) -> bool:
    return isinstance(result.subject, CaseSubject) and _unit(result.subject) in units


def _case_means(scored: Iterable[MetricResult]) -> Iterable[float]:
    return mean_by_case(
        (*_unit(r.subject), r.value)
        for r in scored
        if isinstance(r.subject, CaseSubject) and r.value is not None
    ).values()


def _unit_id(result: MetricResult) -> str:
    """Name the query, if there is one. A plan never repeats a query, so the case is known."""
    subject = result.subject
    if isinstance(subject, CaseSubject) and subject.query_id is not None:
        return subject.query_id
    return _subject_id(result)


def _subject_id(result: MetricResult) -> str:
    """Name the case, so its queries and repetitions count once as coverage."""
    subject = result.subject
    return subject.case_id if isinstance(subject, CaseSubject) else subject.members_sha256


def _best(check: Check) -> float:
    definition = check.definition
    higher = definition.direction is Direction.HIGHER
    return definition.maximum if higher else definition.minimum


def _reaches(check: Check, value: float, threshold: float) -> bool:
    if check.definition.direction is Direction.HIGHER:
        return value >= threshold
    return value <= threshold


def _status_of(reason: Reason | None) -> GateStatus:
    if reason is None:
        return GateStatus.PASS
    proven = reason in (Reason.NOT_PERFECT, Reason.TARGET_MISSED)
    return GateStatus.FAIL if proven else GateStatus.INCONCLUSIVE
