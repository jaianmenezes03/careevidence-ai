"""Fictional policy registry: committed content, interval boundaries and strict loading."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.errors import NotFoundError, ValidationError
from careevidence.ingestion.policies import PolicyRegistry, load_policy_registry

POLICY_DIR = Path(__file__).resolve().parents[2] / "data" / "policies"
TICK = timedelta(microseconds=1)


def _at(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=UTC)


@pytest.fixture(scope="module")
def registry() -> PolicyRegistry:
    return load_policy_registry(POLICY_DIR)


def _revision(registry: PolicyRegistry, policy_id: str, as_of: datetime) -> str | None:
    resolved = registry.resolve(policy_id, as_of)
    return None if resolved is None else resolved.revision


@pytest.mark.unit
def test_registry_has_three_families_with_two_dated_revisions(registry: PolicyRegistry) -> None:
    assert [f.policy_id for f in registry.families] == [
        "fictional-policy-device",
        "fictional-policy-imaging",
        "fictional-policy-referral",
    ]
    for family in registry.families:
        assert sum(r.effective_from is not None for r in family.revisions) >= 2


@pytest.mark.unit
@pytest.mark.parametrize(
    ("policy_id", "as_of", "expected"),
    [
        ("fictional-policy-referral", _at(2025, 7, 1) - TICK, None),
        ("fictional-policy-referral", _at(2025, 7, 1), "v1"),
        ("fictional-policy-referral", _at(2026, 4, 1) - TICK, "v1"),
        ("fictional-policy-referral", _at(2026, 4, 1), "v2"),
        ("fictional-policy-imaging", _at(2026, 3, 1), None),
        ("fictional-policy-imaging", _at(2026, 3, 15) - TICK, None),
        ("fictional-policy-imaging", _at(2026, 3, 15), "v2"),
        ("fictional-policy-imaging", _at(2027, 7, 1) - TICK, "v2"),
        ("fictional-policy-imaging", _at(2027, 7, 1), "v3"),
        ("fictional-policy-device", _at(2030, 1, 1), "v2"),
    ],
)
def test_revision_boundaries(
    registry: PolicyRegistry, policy_id: str, as_of: datetime, expected: str | None
) -> None:
    assert _revision(registry, policy_id, as_of) == expected


@pytest.mark.unit
def test_undated_draft_is_visible_but_never_resolved(registry: PolicyRegistry) -> None:
    device = registry.get("fictional-policy-device")
    assert [r.revision for r in device.undated_revisions] == ["draft-v3"]


@pytest.mark.unit
def test_unknown_policy_raises_not_found(registry: PolicyRegistry) -> None:
    with pytest.raises(NotFoundError):
        registry.get("fictional-policy-unknown")


def _copy_policies(target: Path) -> None:
    for source in POLICY_DIR.glob("*.json"):
        (target / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")


@pytest.mark.unit
def test_checksum_ignores_formatting_but_not_content(
    registry: PolicyRegistry, tmp_path: Path
) -> None:
    _copy_policies(tmp_path)
    target = tmp_path / "device.json"
    payload = json.loads(target.read_text(encoding="utf-8"))
    target.write_text(json.dumps(payload, indent=8), encoding="utf-8", newline="\r\n")
    assert load_policy_registry(tmp_path).sha256 == registry.sha256

    payload["title"] += " changed"
    target.write_text(json.dumps(payload), encoding="utf-8")
    assert load_policy_registry(tmp_path).sha256 != registry.sha256


def _set(key: str, value: object) -> Callable[[dict[str, Any]], None]:
    return lambda payload: payload.__setitem__(key, value)


def _set_revision(key: str, value: object) -> Callable[[dict[str, Any]], None]:
    return lambda payload: payload["revisions"][0].__setitem__(key, value)


@pytest.mark.unit
@pytest.mark.parametrize(
    "corrupt",
    [
        _set("fictional", False),
        _set("policy_id", "real-payer-policy"),
        _set("policy_id", "fictional-policy-imaging"),
        _set("schema_version", 2),
        _set("unexpected", 1),
        _set("revisions", []),
        _set_revision("effective_from", "2025-07-01T00:00:00"),
        _set_revision("effective_from", "not-a-date"),
        _set_revision("effective_from", 1751328000),
        _set_revision("effective_to", None),
        _set_revision("requirements", []),
    ],
)
def test_corrupted_policy_rejected(
    tmp_path: Path, corrupt: Callable[[dict[str, Any]], None]
) -> None:
    _copy_policies(tmp_path)
    target = tmp_path / "device.json"
    payload = json.loads(target.read_text(encoding="utf-8"))
    corrupt(payload)
    target.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_policy_registry(tmp_path)


@pytest.mark.unit
def test_malformed_duplicate_key_and_empty_registry_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        load_policy_registry(tmp_path)
    target = tmp_path / "bad.json"
    for content in ("{", '{"policy_id": "a", "policy_id": "b"}'):
        target.write_text(content, encoding="utf-8")
        with pytest.raises(ValidationError):
            load_policy_registry(tmp_path)
