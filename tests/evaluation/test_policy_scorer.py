"""Policy applicability against uses counted by hand."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.cases import OPEN_SPLITS, load_cases
from careevidence.evaluation.contracts import (
    Draft,
    Evidence,
    ExecutionStatus,
    PolicyLocation,
    RequirementClaim,
    ResultStatus,
    Task,
)
from careevidence.evaluation.scorers.policy import GoverningPolicy, score_policy
from tests.evaluation.builders import evidence, execution

ROOT = Path(__file__).parents[2]
FIXTURE = json.loads((ROOT / "evals/fixtures/policy_applicability.json").read_bytes())
LABEL = GoverningPolicy("case_fixture_1", DatasetSplit.TRAIN, "policy-fixture")
CLAIM = RequirementClaim(requirement_id="r1", status=RequirementStatus.PRESENT)


def section(policy_id: str) -> Evidence:
    location = PolicyLocation(
        kind="policy",
        policy_id=policy_id,
        revision="v1",
        section="s1",
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
    )
    return evidence(evidence_id=policy_id, source_id=policy_id, location=location)


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["name"])
def test_score_matches_the_hand_count(case: dict[str, Any]) -> None:
    policy_id, revision = case["claim"]
    draft = Draft(
        abstained=case.get("abstained", False),
        policy_id=policy_id,
        policy_revision=revision,
        requirements=(CLAIM,) if case.get("requirements") else (),
        citations=tuple(section(name) for name in case.get("cited", [])),
    )
    result = score_policy(execution(draft=draft), LABEL)

    assert [result.numerator, result.denominator] == case["expected"]
    assert [[f.item_id, f.reason_code] for f in result.findings] == case["findings"]


def test_evidence_of_the_patient_is_not_a_use_of_a_policy() -> None:
    draft = Draft(
        abstained=False,
        policy_id="policy-fixture",
        policy_revision="v2",
        citations=(evidence(),),
    )
    assert score_policy(execution(draft=draft), LABEL).denominator == 1


@pytest.mark.parametrize(
    ("change", "status", "reason"),
    [
        (
            {"status": ExecutionStatus.FAILED, "failure_code": "timeout"},
            ResultStatus.ERROR,
            "candidate_failed",
        ),
        ({"output": "{broken", "draft": None}, ResultStatus.ERROR, "output_not_parsed"),
        (
            {"task": Task.RETRIEVAL, "output": None, "draft": None},
            ResultStatus.NOT_APPLICABLE,
            "no_policy_used",
        ),
        ({"draft": Draft(abstained=True)}, ResultStatus.NOT_APPLICABLE, "no_policy_used"),
    ],
)
def test_no_score_has_its_reason(change: dict[str, Any], status: ResultStatus, reason: str) -> None:
    result = score_policy(execution(**change), LABEL)
    assert (result.status, result.reason_code) == (status, reason)


@pytest.mark.parametrize("change", [{"case_id": "case_other"}, {"split": DatasetSplit.SELECTION}])
def test_label_of_another_case_or_split_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        score_policy(execution(**change), LABEL)


def test_long_names_still_give_a_finding() -> None:
    draft = Draft(abstained=False, policy_id="p" * 200, policy_revision="v1")
    assert score_policy(execution(draft=draft), LABEL).value == 0


def test_label_comes_from_the_oracle_case() -> None:
    case = load_cases(ROOT / "data/fixtures/h1", OPEN_SPLITS)[0]
    assert GoverningPolicy.from_oracle(case) == GoverningPolicy(
        case.case_id, case.split, case.policy_id
    )
