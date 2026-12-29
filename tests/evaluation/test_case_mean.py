"""Means that always say what was left out."""

from __future__ import annotations

from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import CaseSubject, MetricResult, Origin, ResultStatus
from careevidence.evaluation.identity import set_subject
from careevidence.evaluation.results import case_mean
from tests.evaluation.builders import SHA_B, result, unscored


def subject(number: int) -> CaseSubject:
    return CaseSubject(kind="case", case_id=f"case_{number}", execution_id=f"execution_{number}")


def scored(number: int, value: float, **change: Any) -> MetricResult:
    counts = {"value": value, "numerator": None, "denominator": None}
    return result(**({"subject": subject(number)} | counts | change))


def test_mean_uses_only_scores_and_counts_the_rest() -> None:
    mean = case_mean(
        [
            scored(1, 1.0),
            scored(2, 0.5),
            unscored(ResultStatus.NOT_APPLICABLE, subject=subject(3)),
            unscored(ResultStatus.ERROR, subject=subject(4)),
        ]
    )
    assert mean.value == 0.75
    assert mean.status_counts == {
        ResultStatus.SUCCESS: 2,
        ResultStatus.ERROR: 1,
        ResultStatus.NOT_APPLICABLE: 1,
        ResultStatus.SKIPPED: 0,
    }


def test_mean_without_any_score_has_no_value() -> None:
    assert case_mean([unscored(ResultStatus.NOT_APPLICABLE)]).value is None


@pytest.mark.parametrize(
    "change",
    [
        {"metric_id": "scope.validity"},
        {"scorer_config_sha256": SHA_B},
        {"scorer_version": "2"},
        {"scorer_engine": "other"},
        {"judge_model_revision": "judge-1"},
        {"judge_prompt_sha256": SHA_B},
        {"candidate_sha256": SHA_B},
        {"candidate_id": "candidate_other"},
        {"dataset_version": "fixtures-2"},
        {"split": DatasetSplit.SELECTION},
        {"origin": Origin.MEASURED},
        {"subject": subject(1), "output_sha256": SHA_B},
    ],
)
def test_scores_that_cannot_be_averaged_are_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        case_mean([scored(1, 1.0), scored(2, 1.0, **change)])


def test_repetitions_are_averaged_and_a_repeated_record_counts_once() -> None:
    first, second = scored(1, 1.0), scored(1, 0.0, repetition=2)
    assert case_mean([first, first, second]).value == 0.5


def test_a_set_or_nothing_has_no_mean() -> None:
    whole = scored(1, 1.0, metric_id="requirements.f1_micro", subject=set_subject(["case_1"]))
    for results in ([whole], []):
        with pytest.raises(ValidationError):
            case_mean(results)
