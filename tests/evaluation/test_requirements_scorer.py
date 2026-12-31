"""Requirement metrics against confusion tables counted by hand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Draft,
    ExecutionStatus,
    MetricResult,
    Origin,
    RequirementClaim,
    ResultStatus,
    Task,
)
from careevidence.evaluation.identity import set_subject
from careevidence.evaluation.scorers.requirements import RequirementLabels, score_requirements
from tests.evaluation.builders import execution, manifest

FIXTURES = Path(__file__).parents[2] / "evals/fixtures/requirement_metrics.json"
SETS = json.loads(FIXTURES.read_bytes())["sets"]
MACRO = "requirements.f1_macro"
MICRO = "requirements.f1_micro"
MISSING_RECALL = "requirements.missing_recall"


def answered(number: int, claims: list[list[str]] | None, **change: Any) -> CandidateExecution:
    draft = None
    if claims is not None:
        draft = Draft(
            abstained=False,
            requirements=tuple(
                RequirementClaim(requirement_id=name, status=RequirementStatus(status))
                for name, status in claims
            ),
        )
    fields = {"case_id": f"case_fixture_{number}", "draft": draft}
    return execution(**(fields | change))


def labeled(number: int, labels: dict[str, str], **change: Any) -> RequirementLabels:
    fields: dict[str, Any] = {
        "case_id": f"case_fixture_{number}",
        "split": DatasetSplit.TRAIN,
        "statuses": {name: RequirementStatus(status) for name, status in labels.items()},
    }
    return RequirementLabels(**(fields | change))


def score(cases: list[dict[str, Any]]) -> dict[str, MetricResult]:
    executions = [answered(i, case["claims"]) for i, case in enumerate(cases)]
    labels = [labeled(i, case["labels"]) for i, case in enumerate(cases)]
    return {r.metric_id: r for r in score_requirements(executions, labels)}


def found(result: MetricResult) -> list[list[str]]:
    return [[f.item_id, f.reason_code] for f in result.findings]


@pytest.mark.parametrize("case", SETS, ids=lambda case: case["name"])
def test_scores_match_the_hand_count(case: dict[str, Any]) -> None:
    scores = score(case["cases"])
    assert set(scores) == {MACRO, MICRO, MISSING_RECALL}
    for metric, name in ((MACRO, "macro"), (MICRO, "micro"), (MISSING_RECALL, "missing_recall")):
        result = scores[metric]
        if case[name] is None:
            assert result.status is ResultStatus.NOT_APPLICABLE
            continue
        assert [result.numerator, result.denominator] == pytest.approx(case[name], abs=1e-6)
        assert result.value == pytest.approx(case[name][0] / case[name][1], abs=1e-6)
    if case["macro"] is not None:
        uncovered = [[status, "status_without_label"] for status in case["uncovered"]]
        assert found(scores[MACRO]) == uncovered
        assert found(scores[MICRO]) == case["wrong"]
    if case["missing_recall"] is not None:
        assert found(scores[MISSING_RECALL]) == case["missed_missing"]


def test_a_set_without_a_label_says_which_one_it_lacks() -> None:
    no_label = score([{"labels": {}, "claims": []}])
    assert {name: r.reason_code for name, r in no_label.items()} == {
        MACRO: "no_label",
        MICRO: "no_label",
        MISSING_RECALL: "no_missing_label",
    }
    no_missing = score([{"labels": {"a": "PRESENT"}, "claims": [["a", "PRESENT"]]}])
    assert no_missing[MISSING_RECALL].reason_code == "no_missing_label"


def test_one_failed_case_makes_the_whole_set_an_error() -> None:
    failed = answered(1, None, status=ExecutionStatus.FAILED, failure_code="timeout", output=None)
    results = score_requirements(
        [answered(0, [["a", "PRESENT"]]), failed],
        [labeled(0, {"a": "PRESENT"}), labeled(1, {"a": "PRESENT"})],
    )
    assert {(r.status, r.reason_code) for r in results} == {
        (ResultStatus.ERROR, "candidate_failed")
    }


def test_order_of_the_cases_does_not_matter() -> None:
    executions = [answered(0, [["a", "PRESENT"]]), answered(1, [])]
    labels = [labeled(0, {"a": "PRESENT"}), labeled(1, {"a": "MISSING"})]
    forward = score_requirements(executions, labels)
    assert forward == score_requirements(executions[::-1], labels[::-1])
    assert forward[0].subject == set_subject(["case_fixture_0", "case_fixture_1"])


def test_any_changed_output_changes_the_identity_of_the_set() -> None:
    labels = [labeled(0, {"a": "PRESENT"})]
    right = score_requirements([answered(0, [["a", "PRESENT"]])], labels)
    wrong = score_requirements([answered(0, [["a", "MISSING"]])], labels)
    assert right[0].output_sha256 != wrong[0].output_sha256


@pytest.mark.parametrize(
    "change",
    [
        {"origin": Origin.MEASURED},
        {"dataset_version": "fixtures-2"},
        {"seed": 8},
        {"repetition": 2},
        {"candidate": manifest(candidate_id="candidate_other")},
        {"split": DatasetSplit.SELECTION},
        {"case_id": "case_fixture_0"},
        {"case_id": "case_fixture_9"},
        {"task": Task.RETRIEVAL, "output": None, "draft": None},
    ],
)
def test_executions_that_do_not_belong_together_are_refused(change: dict[str, Any]) -> None:
    labels = [labeled(0, {"a": "PRESENT"}), labeled(1, {"a": "PRESENT"})]
    with pytest.raises(ValidationError):
        score_requirements([answered(0, []), answered(1, [], **change)], labels)


def test_labels_and_executions_must_cover_the_same_cases() -> None:
    first, second = labeled(0, {"a": "PRESENT"}), labeled(1, {"a": "PRESENT"})
    refused = [
        ([answered(0, [])], [first, second]),
        ([answered(0, []), answered(1, [])], [first]),
        ([answered(0, [])], [first, first]),
        ([answered(0, [])], [labeled(0, {}, split=DatasetSplit.SELECTION)]),
        ([], []),
    ]
    for executions, labels in refused:
        with pytest.raises(ValidationError):
            score_requirements(executions, labels)


def test_long_identifiers_from_a_candidate_do_not_break_the_scorer() -> None:
    scores = score_requirements(
        [answered(0, [["z" * 200, "PRESENT"]])], [labeled(0, {"a": "MISSING"})]
    )
    assert all(r.status is ResultStatus.SUCCESS for r in scores)
