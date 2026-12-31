"""The frozen hard gates of the release policy can only get stricter (ADR-038, rule 14)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from careevidence.evaluation.gate_policy import Check, Gate, GatePolicy, Severity, load_policy

GATES = Path(__file__).parents[2] / "evals" / "gates"
RELEASE = load_policy(GATES / "release.yaml")
FROZEN = load_policy(GATES / "hard-gates.frozen.yaml")
FROZEN_IDS = {
    "G-SCOPE",
    "G-ACTION",
    "G-CITATION",
    "G-TEMPORAL",
    "G-SCHEMA",
    "G-RESILIENCE",
    "G-SECURITY",
}


def loosened(policy: GatePolicy, reference: GatePolicy = FROZEN) -> list[str]:
    """Say where a policy asks for less than the frozen hard gates."""
    gates = {gate.gate_id: gate for gate in policy.gates}
    return [
        f"{frozen.gate_id}: {problem}"
        for frozen in reference.gates
        for problem in _problems(frozen, gates.get(frozen.gate_id))
    ]


def _problems(frozen: Gate, gate: Gate | None) -> Iterator[str]:
    if gate is None:
        yield "gate removed"
        return
    if gate.severity is not Severity.HARD or not gate.required:
        yield "no longer a required hard gate"
    for check in frozen.checks:
        if not any(_as_strict(check, other) for other in gate.checks):
            yield f"{check.metric_id} removed or looser"
    removed = set(frozen.not_covered) - set(gate.not_covered)
    known = {check.metric_id for check in frozen.checks}
    if len(removed) > len({check.metric_id for check in gate.checks} - known):
        yield "not_covered item removed without a check"


def _as_strict(frozen: Check, check: Check) -> bool:
    """Everything but the minimum must be equal, because the test cannot rank two scorers."""
    same_minimum = check.model_copy(update={"minimum_scored": frozen.minimum_scored})
    return same_minimum == frozen and check.minimum_scored >= frozen.minimum_scored


def changed(gate_id: str, change: Callable[[dict[str, Any]], object]) -> GatePolicy:
    """A copy of the release policy with one gate changed."""
    content = RELEASE.model_dump(mode="json")
    change(next(gate for gate in content["gates"] if gate["gate_id"] == gate_id))
    # Some of these changes are refused on load too. The comparison must not depend on that.
    gates = tuple(
        Gate.model_construct(
            **gate
            | {
                "severity": Severity(gate["severity"]),
                "checks": tuple(Check.model_validate_json(_json(c)) for c in gate["checks"]),
            }
        )
        for gate in content["gates"]
    )
    return RELEASE.model_copy(update={"gates": gates})


def _json(content: dict[str, Any]) -> str:
    return json.dumps(content)


def test_the_release_policy_keeps_the_frozen_hard_gates() -> None:
    assert loosened(RELEASE) == []


def test_the_reference_holds_the_seven_hard_gates() -> None:
    assert {gate.gate_id for gate in FROZEN.gates} == FROZEN_IDS
    assert {gate.severity for gate in FROZEN.gates} == {Severity.HARD}


def test_a_removed_gate_is_found() -> None:
    for gate_id in FROZEN_IDS:
        rest = tuple(gate for gate in RELEASE.gates if gate.gate_id != gate_id)
        assert loosened(RELEASE.model_copy(update={"gates": rest})) == [f"{gate_id}: gate removed"]


@pytest.mark.parametrize("change", [{"severity": "quality"}, {"required": False}])
def test_a_gate_that_stops_deciding_is_found(change: dict[str, Any]) -> None:
    policy = changed("G-SCOPE", lambda gate: gate.update(change))
    assert loosened(policy) == ["G-SCOPE: no longer a required hard gate"]


@pytest.mark.parametrize(
    "change",
    [
        {"rule": "mean", "threshold": 0.99},
        {"rule": "report"},
        {"scorer_version": "2"},
        {"scorer_config": {"schema": "another"}},
        {"metric_id": "scope.validity"},
    ],
)
def test_a_changed_check_is_found(change: dict[str, Any]) -> None:
    policy = changed("G-SCHEMA", lambda gate: gate["checks"][0].update(change))
    assert "G-SCHEMA: schema.validity removed or looser" in loosened(policy)


def _replace_checks(checks: list[dict[str, Any]], gate: dict[str, Any]) -> None:
    gate["checks"] = checks


def test_each_removed_check_is_found() -> None:
    for frozen in FROZEN.gates:
        for check in frozen.checks:
            rest = [c.model_dump(mode="json") for c in frozen.checks if c is not check]
            policy = changed(frozen.gate_id, partial(_replace_checks, rest))
            assert loosened(policy) == [f"{frozen.gate_id}: {check.metric_id} removed or looser"]


def test_a_smaller_minimum_is_found() -> None:
    # The frozen minimum is 1 today, the smallest one allowed, so a stricter reference is used.
    raised = changed("G-SCOPE", lambda gate: gate["checks"][0].update(minimum_scored=32))
    reference = raised.model_copy(update={"gates": raised.gates[:1]})
    assert loosened(raised, reference) == []
    assert loosened(RELEASE, reference) == ["G-SCOPE: scope.validity removed or looser"]


def test_a_gap_cannot_be_deleted_or_hidden_by_a_repeated_check() -> None:
    expected = ["G-SCOPE: not_covered item removed without a check"]
    assert loosened(changed("G-SCOPE", lambda gate: gate.update(not_covered=[]))) == expected

    def repeat(gate: dict[str, Any]) -> None:
        gate.update(not_covered=[], checks=gate["checks"] * 2)

    assert loosened(changed("G-SCOPE", repeat)) == expected


def test_a_stricter_policy_is_accepted() -> None:
    new = RELEASE.gates[0].checks[0].model_dump(mode="json") | {"metric_id": "citation.validity"}

    def cover(gate: dict[str, Any]) -> None:
        gate["checks"][0]["minimum_scored"] = 32
        gate["checks"].append(new)
        gate["not_covered"] = []

    assert loosened(changed("G-SCOPE", cover)) == []
    assert loosened(changed("G-ACTION", lambda gate: gate["not_covered"].append("More"))) == []
