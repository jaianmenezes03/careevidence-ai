"""A search that leaks or delivers late context is refused, also when every draft is clean."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.evaluation.contracts import (
    CandidateExecution,
    ContextItem,
    Evidence,
    ExecutionStatus,
    MetricResult,
    Origin,
    PageLocation,
    ResultStatus,
    RetrievedItem,
    Task,
)
from careevidence.evaluation.gate_policy import (
    Check,
    Gate,
    GatePolicy,
    PolicyStatus,
    Rule,
    Severity,
)
from careevidence.evaluation.gates import (
    CheckDecision,
    Decision,
    EvaluationPlan,
    GateStatus,
    Reason,
    decide,
)
from careevidence.evaluation.identity import candidate_sha256
from careevidence.evaluation.scorers.scope import CaseScope, score_scope
from careevidence.evaluation.scorers.temporal import (
    CaseInstant,
    score_context_dates,
    score_ranking_dates,
)
from careevidence.evaluation.sources import Owner, Source, SourceCatalog
from tests.evaluation.builders import SHA_A, evidence, execution, manifest
from tests.evaluation.sources import CASE, FOREIGN, form

SCOPE, DATES = "scope.validity", "temporal.context_validity"
RANKING = "temporal.ranking_validity"
GATES = {"G-SCOPE": SCOPE, "G-TEMPORAL": DATES}
WITH_RANKING = GATES | {"G-RANKING": RANKING}
PAGE = PageLocation(
    kind="page", page=1, box=(0.1, 0.1, 0.9, 0.2), quote="Signed", span_start=6, span_end=12
)
AS_OF = datetime(2026, 3, 1, tzinfo=UTC)
BEFORE, AFTER = datetime(2026, 2, 1, tzinfo=UTC), datetime(2026, 4, 1, tzinfo=UTC)
QUERIES = {"case_1": ("q_1", "q_2"), "case_2": ()}
UNITS = [("case_1", None), ("case_1", "q_1"), ("case_1", "q_2"), ("case_2", None)]


def source(source_id: str, owner: Owner, recorded_at: datetime) -> Source:
    return Source(source_id, "1", SHA_A, owner, form(), recorded_at=recorded_at)


CATALOG = SourceCatalog(
    (
        source("doc_own", CASE, BEFORE),
        source("doc_late", CASE, AFTER),
        source("doc_foreign", FOREIGN, BEFORE),
    )
)
PLAN = EvaluationPlan(
    schema_version=1,
    origin=Origin.SIMULATED,
    dataset_version="fixtures-1",
    split=DatasetSplit.TRAIN,
    candidate_id="candidate_fixture",
    candidate_sha256=candidate_sha256(manifest()),
    cases=tuple(QUERIES),
    seeds=(7,),
    repetitions=1,
    queries=QUERIES,
)


def policy(
    rule: Rule = Rule.PERFECT,
    threshold: float | None = None,
    gates: dict[str, str] = GATES,
) -> GatePolicy:
    return GatePolicy(
        schema_version=1,
        policy_id="fixture",
        version=1,
        status=PolicyStatus.FROZEN,
        release_split=DatasetSplit.TRAIN,
        gates=tuple(
            Gate(
                gate_id=gate_id,
                severity=Severity.HARD if rule is Rule.PERFECT else Severity.QUALITY,
                required=True,
                checks=(
                    Check(
                        metric_id=metric_id,
                        metric_version=1,
                        scorer_version="1",
                        rule=rule,
                        threshold=threshold,
                        minimum_scored=1,
                    ),
                ),
            )
            for gate_id, metric_id in gates.items()
        ),
    )


def run(case_id: str, query_id: str | None, *source_ids: str, **change: Any) -> CandidateExecution:
    """A draft of the whole case, or the search of one query, over the given sources."""
    parts: list[Evidence] = [evidence(source_id=name, location=PAGE) for name in source_ids]
    fields: dict[str, Any] = {
        "case_id": case_id,
        "execution_id": f"execution_{query_id or case_id}",
        "tool_calls": (),
        "retrieved": tuple(
            RetrievedItem(item_id=f"item_{n}", rank=n, score=0.5, evidence=(part,))
            for n, part in enumerate(parts, start=1)
        ),
        "context": tuple(
            ContextItem(item_id=f"item_{n}", text="Signed form.", evidence=(part,))
            for n, part in enumerate(parts, start=1)
        ),
        "draft": None,
    }
    if query_id is not None:
        fields |= {"query_id": query_id, "task": Task.RETRIEVAL, "output": None}
    return execution(**(fields | change))


def scores(*changed: CandidateExecution) -> list[MetricResult]:
    """Score every planned run with the real scorers. All are clean, except the changed ones."""
    runs = {unit: run(*unit, "doc_own") for unit in UNITS}
    runs |= {(found.case_id, found.query_id): found for found in changed}
    return [
        score
        for found in runs.values()
        for score in (
            score_scope(
                found,
                CaseScope(found.case_id, found.split, "tenant_fixture", "patient_fixture"),
                CATALOG,
            ),
            score_context_dates(found, CaseInstant(found.case_id, found.split, AS_OF), (), CATALOG),
        )
    ]


def judge(found: list[MetricResult], **rule: Any) -> Decision:
    return decide(policy(**rule), PLAN, found)


def checks(decision: Decision) -> dict[str, CheckDecision]:
    return {gate.gate_id: gate.checks[0] for gate in decision.gates}


def test_clean_drafts_and_clean_searches_pass_both_gates() -> None:
    found = checks(judge(scores()))
    assert {gate_id: check.status for gate_id, check in found.items()} == dict.fromkeys(
        GATES, GateStatus.PASS
    )
    # Two drafts and two queries.
    assert {(check.planned, check.missing) for check in found.values()} == {(4, 0)}


@pytest.mark.parametrize(
    ("source_id", "gate_id"), [("doc_foreign", "G-SCOPE"), ("doc_late", "G-TEMPORAL")]
)
def test_one_bad_search_is_refused_by_its_gate_alone(source_id: str, gate_id: str) -> None:
    decision = judge(scores(run("case_1", "q_2", "doc_own", source_id)))
    assert (decision.status, decision.refused_by) == (GateStatus.FAIL, (gate_id,))
    found = checks(decision)[gate_id]
    assert (found.reason, found.imperfect) == (Reason.NOT_PERFECT, ("q_2",))


def test_a_leak_in_the_draft_is_still_refused_when_every_search_is_clean() -> None:
    decision = judge(scores(run("case_1", None, "doc_foreign")))
    assert decision.refused_by == ("G-SCOPE",)
    assert checks(decision)["G-SCOPE"].imperfect == ("case_1",)


@pytest.mark.parametrize("metric_id", GATES.values())
@pytest.mark.parametrize("unit", UNITS)
def test_a_missing_draft_or_query_leaves_the_gate_inconclusive(
    metric_id: str, unit: tuple[str, str | None]
) -> None:
    def is_absent(score: MetricResult) -> bool:
        subject = score.subject
        assert subject.kind == "case"
        return score.metric_id == metric_id and (subject.case_id, subject.query_id) == unit

    decision = judge([score for score in scores() if not is_absent(score)])
    gate_id = next(name for name, metric in GATES.items() if metric == metric_id)
    assert (decision.status, decision.undecided) == (GateStatus.INCONCLUSIVE, (gate_id,))
    assert checks(decision)[gate_id].reason is Reason.MISSING_RESULTS


def test_a_search_that_failed_is_not_a_clean_search() -> None:
    failed = run("case_1", "q_1", status=ExecutionStatus.FAILED, failure_code="timeout")
    decision = judge(scores(failed))
    assert decision.undecided == tuple(GATES)
    assert {c.reason for c in checks(decision).values()} == {Reason.UNSCORED_RESULTS}


def test_a_ranking_without_context_shows_that_its_dates_were_not_judged() -> None:
    ranking = run("case_1", "q_1", "doc_late", context=())
    found = checks(judge(scores(ranking)))["G-TEMPORAL"]
    assert found.status is GateStatus.PASS
    assert found.status_counts[ResultStatus.NOT_APPLICABLE] == 1


def test_the_mean_gives_every_case_the_same_weight() -> None:
    # Case 1 has 1, 1 and 0, and case 2 has 1. By case it is (2/3 + 1) / 2 = 5/6, and by score 3/4,
    # which would miss the threshold of 0.8.
    decision = judge(scores(run("case_1", "q_1", "doc_foreign")), rule=Rule.MEAN, threshold=0.8)
    assert checks(decision)["G-SCOPE"].value == pytest.approx(5 / 6)
    assert checks(decision)["G-SCOPE"].status is GateStatus.PASS


# --- Dates of the ranking ----------------------------------------------------


def ranking_scores(*changed: CandidateExecution) -> list[MetricResult]:
    """The scores of ``scores``, and the dates of the ranking of the same runs."""
    runs = {unit: run(*unit, "doc_own") for unit in UNITS}
    runs |= {(found.case_id, found.query_id): found for found in changed}
    return scores(*changed) + [
        score_ranking_dates(found, CaseInstant(found.case_id, found.split, AS_OF), (), CATALOG)
        for found in runs.values()
    ]


@pytest.mark.parametrize("unit", UNITS)
def test_a_late_ranking_without_context_is_refused_only_by_a_check_that_reads_it(
    unit: tuple[str, str | None],
) -> None:
    found = ranking_scores(run(*unit, "doc_own", "doc_late", context=()))

    decision = judge(found, gates=WITH_RANKING)
    assert decision.refused_by == ("G-RANKING",)
    assert checks(decision)["G-RANKING"].imperfect == (unit[1] or unit[0],)
    # Without that check every gate passes, which is the gap this metric closes.
    assert {c.status for c in checks(judge(found)).values()} == {GateStatus.PASS}


@pytest.mark.parametrize("unit", UNITS)
def test_a_missing_ranking_score_leaves_its_gate_inconclusive(unit: tuple[str, str | None]) -> None:
    clean = ranking_scores()
    passed = checks(judge(clean, gates=WITH_RANKING))
    assert {c.status for c in passed.values()} == {GateStatus.PASS}

    def is_absent(score: MetricResult) -> bool:
        subject = score.subject
        assert subject.kind == "case"
        return score.metric_id == RANKING and (subject.case_id, subject.query_id) == unit

    decision = judge([s for s in clean if not is_absent(s)], gates=WITH_RANKING)
    assert (decision.status, decision.undecided) == (GateStatus.INCONCLUSIVE, ("G-RANKING",))
    assert checks(decision)["G-RANKING"].reason is Reason.MISSING_RESULTS


def test_ranking_scores_do_not_change_the_gates_that_do_not_read_them() -> None:
    late = run("case_1", "q_1", "doc_late", context=())
    assert judge(ranking_scores(late)).gates == judge(scores(late)).gates
