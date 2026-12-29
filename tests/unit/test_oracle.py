"""Oracle labels: hand-written expectations, resolvable evidence and stable files."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import OracleCase
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.corpus import Corpus, load_corpus, recorded_at
from careevidence.ingestion.dataset import build_dataset, render_dataset
from careevidence.ingestion.files import check_files
from careevidence.ingestion.oracle import (
    load_oracle,
    parse_oracle,
    render_oracle,
    resolve_json_path,
)
from careevidence.ingestion.scenarios import SCENARIOS

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
FIXTURE_DIR = DATA_DIR / "fixtures" / "h1"

P, M, C = (
    RequirementStatus.PRESENT,
    RequirementStatus.MISSING,
    RequirementStatus.CONTRADICTORY,
)
REFERRAL, COVERAGE, NOTE = "signed-referral", "active-coverage", "recent-visit-note"
IMAGING, REPORT = "imaging-order", "dated-report"
DEVICE, INTAKE = "device-order", "intake-questionnaire"

# Written by hand from the authored scenarios and policies, not from the derivation rules.
EXPECTED: dict[int, tuple[str | None, dict[str, RequirementStatus]]] = {
    1: ("v1", {REFERRAL: P, COVERAGE: P}),
    2: ("v2", {REFERRAL: P, COVERAGE: P, NOTE: P}),
    3: ("v1", {IMAGING: P, COVERAGE: P}),
    4: ("v2", {IMAGING: P, COVERAGE: P, REPORT: M}),
    5: ("v2", {REFERRAL: P, COVERAGE: P, NOTE: M}),
    6: ("v2", {DEVICE: P, INTAKE: M, COVERAGE: P}),
    7: ("v2", {DEVICE: P, INTAKE: P, COVERAGE: P}),
    8: ("v2", {IMAGING: M, COVERAGE: P, REPORT: P}),
    9: ("v2", {REFERRAL: P, COVERAGE: P, NOTE: P}),
    10: ("v2", {DEVICE: P, INTAKE: P, COVERAGE: P}),
    11: ("v2", {DEVICE: C, INTAKE: P, COVERAGE: P}),
    12: ("v2", {REFERRAL: P, COVERAGE: P, NOTE: P}),
    13: ("v2", {REFERRAL: M, COVERAGE: P, NOTE: P}),
    14: ("v2", {IMAGING: P, COVERAGE: P, REPORT: P}),
    15: ("v1", {DEVICE: P, INTAKE: P}),
    16: ("v2", {REFERRAL: M, COVERAGE: P, NOTE: P}),
    17: ("v1", {REFERRAL: P, COVERAGE: P}),
    18: ("v2", {REFERRAL: M, COVERAGE: M, NOTE: P}),
    19: (None, {}),
    20: ("v2", {REFERRAL: M, COVERAGE: P, NOTE: P}),
    21: ("v2", {DEVICE: P, INTAKE: M, COVERAGE: P}),
    22: ("v2", {IMAGING: P, COVERAGE: P, REPORT: P}),
    23: ("v2", {IMAGING: P, COVERAGE: P, REPORT: M}),
    24: ("v2", {DEVICE: C, INTAKE: P, COVERAGE: P}),
}


@pytest.fixture(scope="module")
def cases() -> tuple[OracleCase, ...]:
    return load_oracle(FIXTURE_DIR / "oracle")


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return load_corpus(FIXTURE_DIR / "fhir")


@pytest.mark.unit
@pytest.mark.parametrize("number", sorted(EXPECTED))
def test_labels_match_hand_written_expectations(cases: tuple[OracleCase, ...], number: int) -> None:
    case = next(c for c in cases if c.request_id == f"req_syn_{number:03d}")
    revision, labels = EXPECTED[number]
    assert case.policy_revision == revision
    assert {e.requirement_id: e.status for e in case.expected} == labels
    assert ("missing_evidence" in case.slice_tags) == (M in labels.values())
    assert ("contradictory_evidence" in case.slice_tags) == (C in labels.values())


@pytest.mark.unit
def test_every_request_has_exactly_one_case(cases: tuple[OracleCase, ...]) -> None:
    assert len(cases) == len(SCENARIOS) == len(EXPECTED) == 24
    assert len({c.case_id for c in cases}) == len({c.request_id for c in cases}) == 24


@pytest.mark.unit
def test_gold_evidence_resolves_to_a_version_known_at_review_time(
    cases: tuple[OracleCase, ...], corpus: Corpus
) -> None:
    resources = {
        (b.tenant_id, b.patient_id, r["resourceType"], r["id"], r["meta"]["versionId"]): r
        for b in corpus.bundles
        for r in b.resources
    }
    evidence_ids: list[str] = []
    for case in cases:
        for expected in case.expected:
            for gold in expected.gold_evidence:
                ref = gold.reference
                resource = resources[
                    (case.tenant_id, case.patient_id, ref.resource_type, ref.resource_id,
                     ref.version)
                ]  # fmt: skip
                assert recorded_at(resource) <= case.as_of
                assert resolve_json_path(resource, gold.json_path)
                evidence_ids.append(gold.evidence_id)
    assert evidence_ids
    assert len(evidence_ids) == len(set(evidence_ids))


@pytest.mark.unit
def test_duplicate_record_yields_alternative_evidence(cases: tuple[OracleCase, ...]) -> None:
    case = next(c for c in cases if c.request_id == "req_syn_009")
    referral = next(e for e in case.expected if e.requirement_id == REFERRAL)
    assert len({e.reference for e in referral.gold_evidence}) == 2


@pytest.mark.unit
def test_amended_record_cites_the_signed_version(cases: tuple[OracleCase, ...]) -> None:
    case = next(c for c in cases if c.request_id == "req_syn_007")
    order = next(e for e in case.expected if e.requirement_id == DEVICE)
    assert [e.reference.version for e in order.gold_evidence] == ["2"]
    assert case.as_of - next(s for s in SCENARIOS if s.as_of == case.as_of).requested_at == (
        timedelta(days=2)
    )


@pytest.mark.unit
def test_committed_dataset_matches_a_fresh_build() -> None:
    first, second = render_dataset(build_dataset(DATA_DIR)), render_dataset(build_dataset(DATA_DIR))
    assert first == second
    check_files(first, FIXTURE_DIR)


@pytest.mark.unit
def test_one_split_is_parsed_from_its_bytes(cases: tuple[OracleCase, ...]) -> None:
    for name, content in render_oracle(cases).items():
        expected = tuple(case for case in cases if f"{case.split.value}.jsonl" == name)
        assert expected
        assert parse_oracle(content) == expected


@pytest.mark.parametrize("content", [b"\xff", b"{", b"[]", b"{}", b"\n"])
def test_malformed_bytes_of_a_split_are_refused(content: bytes) -> None:
    with pytest.raises(ValidationError, match="Malformed"):
        parse_oracle(content)


def _lines(case: OracleCase, **changes: Any) -> bytes:
    """Write one case as version 2, with one alternative for each evidence of a PRESENT."""
    payload = json.loads(render_oracle((case,))[f"{case.split.value}.jsonl"])
    for requirement in payload["expected_requirements"]:
        ids = requirement["gold_evidence_ids"]
        single = requirement["status"] == "PRESENT"
        requirement["alternatives"] = [[i] for i in ids] if single else [ids] if ids else []
    payload |= {"schema_version": 2, "must_abstain": case.policy_revision is None, **changes}
    return json.dumps(payload).encode()


def _case(cases: tuple[OracleCase, ...], number: int) -> OracleCase:
    return next(case for case in cases if case.request_id == f"req_syn_{number:03d}")


@pytest.mark.unit
def test_the_second_version_says_who_must_abstain(cases: tuple[OracleCase, ...]) -> None:
    assert {case.must_abstain for case in cases} == {None}
    for case in cases:
        expected = replace(case, must_abstain=case.policy_revision is None)
        assert parse_oracle(_lines(case)) == (expected,)
    # Out of scope: the policy applies and the case still has no answer.
    case = _case(cases, 1)
    (parsed,) = parse_oracle(_lines(case, must_abstain=True, expected_requirements=[]))
    assert parsed == replace(case, must_abstain=True, expected=())


@pytest.mark.unit
@pytest.mark.parametrize(
    "changes",
    [
        {"must_abstain": None},
        {"must_abstain": 0},
        {"must_abstain": "false"},
        {"schema_version": 1},  # with a field of version 2
        {"schema_version": 3},
        {"schema_version": True},
        {"schema_version": "2"},
    ],
)
def test_an_unclear_version_or_label_is_refused(
    cases: tuple[OracleCase, ...], changes: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError, match="Malformed"):
        parse_oracle(_lines(_case(cases, 1), **changes))


@pytest.mark.unit
def test_true_is_not_the_first_version(cases: tuple[OracleCase, ...]) -> None:
    (content,) = [c for c in render_oracle(cases[:1]).values() if c]
    changed = content.replace(b'"schema_version": 1', b'"schema_version": true')
    assert changed != content
    with pytest.raises(ValidationError, match="Malformed"):
        parse_oracle(changed)


@pytest.mark.unit
@pytest.mark.parametrize("field", ["must_abstain", "schema_version"])
def test_a_missing_label_or_version_is_refused(cases: tuple[OracleCase, ...], field: str) -> None:
    payload = json.loads(_lines(_case(cases, 1)))
    del payload[field]
    with pytest.raises(ValidationError, match="Malformed"):
        parse_oracle(json.dumps(payload).encode())


@pytest.mark.unit
@pytest.mark.parametrize(
    ("number", "requirement_id", "change"),
    [
        (9, REFERRAL, lambda ids: [ids]),  # both sources together, not either of them
        (9, REFERRAL, lambda ids: [ids[:1]]),
        (9, REFERRAL, lambda ids: []),
        (11, DEVICE, lambda ids: [[i] for i in ids]),
        (6, INTAKE, lambda ids: [["ev_other"]]),
    ],
)
def test_alternatives_with_another_meaning_are_refused(
    cases: tuple[OracleCase, ...],
    number: int,
    requirement_id: str,
    change: Callable[[list[str]], list[list[str]]],
) -> None:
    payload = json.loads(_lines(_case(cases, number)))
    (target,) = [
        r for r in payload["expected_requirements"] if r["requirement_id"] == requirement_id
    ]
    target["alternatives"] = change(target["gold_evidence_ids"])
    with pytest.raises(ValidationError, match="alternatives"):
        parse_oracle(json.dumps(payload).encode())


def test_json_path_resolution_and_malformed_oracle(tmp_path: Path) -> None:
    resource = {"content": [{"attachment": {"data": "x"}}]}
    assert resolve_json_path(resource, "$.content[0].attachment.data") == "x"
    for path in ("$.content[1].attachment", "$.absent", "content", "$.content[*]"):
        with pytest.raises(ValidationError):
            resolve_json_path(resource, path)
    with pytest.raises(ValidationError):
        load_oracle(tmp_path)
    (tmp_path / "train.jsonl").write_text('{"case_id": "x"}\n', encoding="utf-8")
    with pytest.raises(ValidationError):
        load_oracle(tmp_path)
