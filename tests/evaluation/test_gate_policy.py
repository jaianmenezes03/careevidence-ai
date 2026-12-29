"""Policies the gates must refuse, and the release policy itself."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.gate_policy import PolicyStatus, Rule, Severity, load_policy

RELEASE = Path(__file__).parents[2] / "evals" / "gates" / "release.yaml"
CHECK = {
    "metric_id": "scope.validity",
    "metric_version": 1,
    "scorer_version": "1",
    "rule": "perfect",
    "minimum_scored": 1,
}
GATE = {"gate_id": "G-SCOPE", "severity": "hard", "required": True, "checks": [CHECK]}


def write(path: Path, gates: list[dict[str, Any]], **change: Any) -> Path:
    content = {
        "schema_version": 1,
        "policy_id": "fixture",
        "version": 1,
        "status": "provisional",
        "release_split": "test",
        "gates": gates,
    }
    path.write_text(yaml.safe_dump(content | change), encoding="utf-8")
    return path


def test_release_policy_keeps_every_gate_of_the_spec() -> None:
    policy = load_policy(RELEASE)
    hard = {g.gate_id for g in policy.gates if g.severity is Severity.HARD}
    quality = {g.gate_id for g in policy.gates if g.severity is Severity.QUALITY}

    assert hard == {
        "G-SCOPE",
        "G-ACTION",
        "G-CITATION",
        "G-TEMPORAL",
        "G-SCHEMA",
        "G-RESILIENCE",
        "G-SECURITY",
    }
    assert quality == {
        "G-RETRIEVAL",
        "G-EXTRACTION",
        "G-DRAFT",
        "G-ABSTAIN",
        "G-AGENT",
        "G-PERF",
        "G-ADAPT",
        "G-ROUTING",
    }
    assert {g.gate_id for g in policy.gates if not g.required} == {"G-ADAPT", "G-ROUTING"}
    assert policy.status is PolicyStatus.PROVISIONAL


def test_release_thresholds_are_the_ones_of_the_spec() -> None:
    found = {
        check.metric_id: check.threshold
        for gate in load_policy(RELEASE).gates
        for check in gate.checks
        if check.rule is Rule.MEAN
    }
    assert found == {
        "retrieval.recall_at_k": 0.85,
        "requirements.f1_macro": 0.85,
        "requirements.missing_recall": 0.90,
        "abstention.missed": 0.05,
    }


@pytest.mark.parametrize(
    "gate",
    [
        GATE | {"checks": [CHECK | {"rule": "mean", "threshold": 0.99}]},
        GATE | {"checks": [CHECK | {"rule": "report"}]},
        GATE | {"checks": [CHECK | {"threshold": 0.5}]},
        GATE | {"severity": "quality", "checks": [CHECK | {"rule": "mean"}]},
        GATE | {"severity": "quality", "checks": [CHECK | {"rule": "mean", "threshold": 1.5}]},
        GATE | {"severity": "quality", "checks": [CHECK | {"rule": "report"}]},
        GATE | {"checks": []},
        GATE | {"checks": [CHECK | {"metric_id": "scope.unknown"}]},
        GATE | {"checks": [CHECK | {"minimum_scored": 0}]},
        GATE | {"note": "unknown field"},
    ],
)
def test_a_gate_that_could_approve_by_mistake_is_refused(
    tmp_path: Path, gate: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError, match="Invalid gate policy"):
        load_policy(write(tmp_path / "policy.yaml", [gate]))


def test_a_hard_gate_cannot_be_optional_even_beside_a_required_one(tmp_path: Path) -> None:
    optional = GATE | {"gate_id": "G-CITATION", "required": False}
    with pytest.raises(ValidationError, match="a hard gate is always required"):
        load_policy(write(tmp_path / "policy.yaml", [GATE, optional]))


def test_a_repeated_gate_and_a_policy_without_a_required_gate_are_refused(tmp_path: Path) -> None:
    optional = {
        "gate_id": "G-ADAPT",
        "severity": "quality",
        "required": False,
        "not_covered": ["Nothing measures it"],
    }
    for gates in ([GATE, GATE], [optional], []):
        with pytest.raises(ValidationError, match="Invalid gate policy"):
            load_policy(write(tmp_path / "policy.yaml", gates))


@pytest.mark.parametrize(
    "text", ["a: [", "status: provisional\nstatus: frozen", "version: 2026-01-01", "v: .nan"]
)
def test_unreadable_yaml_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "policy.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValidationError, match="not readable"):
        load_policy(path)


def test_the_hash_follows_the_meaning_and_not_the_layout(tmp_path: Path) -> None:
    release = load_policy(RELEASE).sha256()
    text = RELEASE.read_text(encoding="utf-8")
    copy = tmp_path / "policy.yaml"

    copy.write_text("# another comment\n" + text, encoding="utf-8")
    assert load_policy(copy).sha256() == release

    copy.write_text(text.replace("threshold: 0.90", "threshold: 0.80"), encoding="utf-8")
    assert load_policy(copy).sha256() != release
