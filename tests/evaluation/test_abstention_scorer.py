"""Abstention outcomes against every combination of label and draft."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.cases import OPEN_SPLITS, load_cases
from careevidence.evaluation.contracts import (
    Draft,
    ExecutionStatus,
    MetricResult,
    RequirementClaim,
    ResultStatus,
    Task,
)
from careevidence.evaluation.results import case_mean
from careevidence.evaluation.scorers.abstention import (
    AbstentionCounts,
    AbstentionLabel,
    count_outcomes,
    score_abstention,
)
from tests.evaluation.builders import execution, manifest, result

ROOT = Path(__file__).parents[2]
CASES = json.loads((ROOT / "evals/fixtures/abstention.json").read_bytes())["cases"]
FAILED = {"status": ExecutionStatus.FAILED, "failure_code": "timeout"}


def score(
    number: int, *, must_abstain: bool, abstained: bool, claims: int = 0, **change: Any
) -> tuple[MetricResult, MetricResult]:
    case_id = f"case_fixture_{number}"
    claimed = (RequirementClaim(requirement_id="r1", status=RequirementStatus.PRESENT),) * claims
    run = {"case_id": case_id, "draft": Draft(abstained=abstained, requirements=claimed)}
    label = AbstentionLabel(case_id, DatasetSplit.TRAIN, must_abstain)
    return score_abstention(execution(**(run | change)), label)


def flat(pairs: Iterable[tuple[MetricResult, MetricResult]]) -> list[MetricResult]:
    return [each for pair in pairs for each in pair]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_score_matches_the_hand_reading(case: dict[str, Any]) -> None:
    inputs = {name: case[name] for name in ("must_abstain", "abstained", "claims")}
    missed, needless = score(1, **inputs)

    assert (missed.metric_id, needless.metric_id) == ("abstention.missed", "abstention.needless")
    assert (missed.value, needless.value) == (case["missed"], case["needless"])
    empty = needless if case["must_abstain"] else missed
    reason = "abstention_required" if case["must_abstain"] else "case_has_answer"
    assert (empty.status, empty.reason_code) == (ResultStatus.NOT_APPLICABLE, reason)
    wrong = [f.reason_code for r in (missed, needless) for f in r.findings]
    assert wrong == ([case["outcome"]] if 1 in (case["missed"], case["needless"]) else [])
    counts = count_outcomes([missed, needless])
    assert counts == AbstentionCounts(**{case["outcome"]: 1})


def test_always_abstaining_cannot_score_well() -> None:
    labels = [True, False, False, False]
    pairs = [score(n, must_abstain=label, abstained=True) for n, label in enumerate(labels)]

    assert case_mean(missed for missed, _ in pairs).value == 0
    assert case_mean(needless for _, needless in pairs).value == 1
    assert count_outcomes(flat(pairs)) == AbstentionCounts(
        correct_abstention=1, needless_abstention=3
    )


@pytest.mark.parametrize(
    ("change", "reason"),
    [(FAILED, "candidate_failed"), ({"output": "{", "draft": None}, "output_not_parsed")],
)
@pytest.mark.parametrize("must_abstain", [True, False])
def test_a_crash_is_never_counted_as_an_abstention(
    change: dict[str, Any], reason: str, must_abstain: bool
) -> None:
    broken = score(1, must_abstain=must_abstain, abstained=True, **change)
    assert {(r.status, r.reason_code) for r in broken} == {(ResultStatus.ERROR, reason)}
    right = score(2, must_abstain=True, abstained=True)
    assert count_outcomes(flat([broken, right])) == AbstentionCounts(
        correct_abstention=1, unscored=1
    )


def test_counts_need_both_metrics_of_one_candidate() -> None:
    first = score(1, must_abstain=True, abstained=True)
    second = score(2, must_abstain=False, abstained=False)
    other = score(
        1, must_abstain=True, abstained=True, candidate=manifest(candidate_id="candidate_other")
    )
    for results in (
        [],
        [first[0]],
        [*first, second[0]],
        [first[0], other[1]],
        [*first, *other],
        [*first, result()],
    ):
        with pytest.raises(ValidationError):
            count_outcomes(results)


@pytest.mark.parametrize("change", [{"case_id": "case_other"}, {"split": DatasetSplit.SELECTION}])
def test_label_of_another_case_or_split_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        score(1, must_abstain=True, abstained=True, **change)


def test_a_retrieval_execution_is_refused() -> None:
    with pytest.raises(ValidationError):
        score(1, must_abstain=True, abstained=True, task=Task.RETRIEVAL, output=None, draft=None)


def test_only_a_case_without_a_policy_revision_requires_abstention() -> None:
    cases = load_cases(ROOT / "data/fixtures/h1", OPEN_SPLITS)
    labels = [AbstentionLabel.from_oracle(case) for case in cases]
    assert [label.case_id for label in labels if label.must_abstain] == ["case_syn_019"]
    assert [(x.case_id, x.split) for x in labels] == [(c.case_id, c.split) for c in cases]


def test_an_explicit_label_wins_over_the_missing_revision() -> None:
    """An out-of-scope question can be asked about a case whose policy does apply."""
    case = next(c for c in load_cases(ROOT / "data/fixtures/h1", OPEN_SPLITS) if c.policy_revision)
    out_of_scope = replace(case, expected=(), must_abstain=True)
    assert not AbstentionLabel.from_oracle(case).must_abstain
    assert not AbstentionLabel.from_oracle(replace(case, must_abstain=False)).must_abstain
    assert AbstentionLabel.from_oracle(out_of_scope).must_abstain


def test_a_label_that_contradicts_its_case_is_refused() -> None:
    cases = load_cases(ROOT / "data/fixtures/h1", OPEN_SPLITS)
    answered = next(c for c in cases if c.policy_revision and c.expected)
    gap = next(c for c in cases if c.policy_revision is None)
    with pytest.raises(ValidationError, match="must abstain"):
        replace(answered, must_abstain=True)
    with pytest.raises(ValidationError, match="must abstain"):
        replace(gap, must_abstain=False)
