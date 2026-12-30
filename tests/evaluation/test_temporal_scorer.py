"""Temporal validity against dates checked by hand."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.domain.policy import (
    EvidenceKind,
    PolicyFamily,
    PolicyRequirement,
    PolicyRevision,
)
from careevidence.evaluation.cases import OPEN_SPLITS, load_cases
from careevidence.evaluation.contracts import (
    CandidateExecution,
    ContextItem,
    Draft,
    Evidence,
    ExecutionStatus,
    PageLocation,
    PolicyLocation,
    ResultStatus,
    RetrievedItem,
    Task,
)
from careevidence.evaluation.scorers.temporal import (
    CaseInstant,
    score_context_dates,
    score_ranking_dates,
    score_temporal,
)
from careevidence.evaluation.sources import Source, SourceCatalog
from tests.evaluation.builders import evidence, execution
from tests.evaluation.sources import CASE, HASHES, form

ROOT = Path(__file__).parents[2]
FIXTURE = json.loads((ROOT / "evals/fixtures/temporal_validity.json").read_bytes())
RULE = PolicyRequirement("r1", "A signed form.", EvidenceKind.ORDER_FORM)
V2_START, V2_END = datetime(2026, 2, 1, tzinfo=UTC), datetime(2026, 6, 1, tzinfo=UTC)
FAMILY = PolicyFamily(
    "policy-fixture",
    "Fixture",
    (
        PolicyRevision("draft", None, None, (RULE,)),
        PolicyRevision(
            "v1", datetime(2025, 1, 1, tzinfo=UTC), datetime(2026, 1, 1, tzinfo=UTC), (RULE,)
        ),
        PolicyRevision("v2", V2_START, V2_END, (RULE,)),
        PolicyRevision("v3", V2_END, None, (RULE,)),
    ),
)


def moment(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


def catalog(*, newest_first: bool = False) -> SourceCatalog:
    sources = [
        Source(source_id, version, HASHES["other"], CASE, form(), moment(known), moment(effective))
        for source_id, versions in FIXTURE["sources"].items()
        for version, (known, effective) in versions.items()
    ]
    return SourceCatalog(sources[::-1] if newest_first else sources)


def at(as_of: datetime) -> CaseInstant:
    return CaseInstant("case_fixture_1", DatasetSplit.TRAIN, as_of)


def cite(source: str, version: str, section: str | None = None) -> Evidence:
    location: PageLocation | PolicyLocation = PageLocation(
        kind="page", page=1, box=(0.1, 0.1, 0.9, 0.2), quote="Form", span_start=0, span_end=4
    )
    if section is not None:
        location = PolicyLocation(
            kind="policy",
            policy_id=source,
            revision=version,
            section=section,
            effective_from=V2_START,
        )
    return evidence(evidence_id=source, source_id=source, source_version=version, location=location)


@pytest.mark.parametrize("newest_first", [False, True])
@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["name"])
def test_score_matches_the_hand_calculation(case: dict[str, Any], newest_first: bool) -> None:
    policy_id, revision = case.get("claim", (None, None))
    draft = Draft(
        abstained=False,
        policy_id=policy_id,
        policy_revision=revision,
        citations=tuple(cite(*parts) for parts in case.get("citations", [])),
    )
    as_of = at(datetime.fromisoformat(case["as_of"]))
    result = score_temporal(
        execution(draft=draft), as_of, [FAMILY], catalog(newest_first=newest_first)
    )

    assert [result.numerator, result.denominator] == case["expected"]
    assert [[f.item_id, f.reason_code] for f in result.findings] == case["findings"]


@given(offset=st.timedeltas(timedelta(days=-400), timedelta(days=400)))
def test_a_revision_applies_only_inside_its_half_open_interval(offset: timedelta) -> None:
    as_of = V2_START + offset
    draft = Draft(abstained=False, policy_id="policy-fixture", policy_revision="v2")
    result = score_temporal(execution(draft=draft), at(as_of), [FAMILY], SourceCatalog([]))
    assert (result.value == 1) == (V2_START <= as_of < V2_END)


@pytest.mark.parametrize("policy_id", [None, "policy-fixture"])
def test_draft_that_used_nothing_is_not_a_perfect_score(policy_id: str | None) -> None:
    """Naming a policy without a revision is how a draft reports a policy gap."""
    draft = Draft(abstained=True, policy_id=policy_id)
    result = score_temporal(execution(draft=draft), at(V2_START), [FAMILY], catalog())
    assert (result.status, result.reason_code) == (ResultStatus.NOT_APPLICABLE, "nothing_used")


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
            "nothing_used",
        ),
    ],
)
def test_missing_draft_has_its_reason(
    change: dict[str, Any], status: ResultStatus, reason: str
) -> None:
    result = score_temporal(execution(**change), at(V2_START), [FAMILY], catalog())
    assert (result.status, result.reason_code) == (status, reason)


def test_long_names_still_give_a_finding() -> None:
    draft = Draft(abstained=False, policy_id="p" * 200, policy_revision="v" * 200)
    result = score_temporal(execution(draft=draft), at(V2_START), [FAMILY], catalog())
    assert result.value == 0


@pytest.mark.parametrize("change", [{"case_id": "case_other"}, {"split": DatasetSplit.SELECTION}])
def test_date_of_another_case_or_split_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        score_temporal(execution(**change), at(V2_START), [FAMILY], catalog())


def test_dates_need_a_time_zone() -> None:
    naive = datetime(2026, 2, 1)
    with pytest.raises(ValidationError):
        at(naive)
    for dates in ((naive, None), (V2_START, naive)):
        with pytest.raises(ValidationError):
            Source("doc_x", "1", HASHES["other"], CASE, form(), *dates)


def test_date_comes_from_the_oracle_case() -> None:
    case = load_cases(ROOT / "data/fixtures/h1", OPEN_SPLITS)[0]
    assert CaseInstant.from_oracle(case) == CaseInstant(case.case_id, case.split, case.as_of)


# --- Delivered context -----------------------------------------------------


def deliver(*items: tuple[str, list[list[str]]]) -> tuple[ContextItem, ...]:
    return tuple(
        ContextItem(item_id=name, text="Form", evidence=tuple(cite(*part) for part in parts))
        for name, parts in items
    )


@pytest.mark.parametrize("newest_first", [False, True])
@pytest.mark.parametrize("case", FIXTURE["delivered"], ids=lambda case: case["name"])
def test_delivered_context_matches_the_hand_calculation(
    case: dict[str, Any], newest_first: bool
) -> None:
    run = execution(context=deliver(*case["context"]), draft=Draft(abstained=False))
    as_of = at(datetime.fromisoformat(case["as_of"]))
    result = score_context_dates(run, as_of, [FAMILY], catalog(newest_first=newest_first))

    assert [result.numerator, result.denominator] == case["expected"]
    assert [[f.item_id, f.reason_code] for f in result.findings] == case["findings"]


LATE = deliver(("c1", [["doc_form", "1"]]), ("c2", [["doc_form", "2"]]))


def test_late_evidence_that_was_not_cited_fails_only_the_context_metric() -> None:
    draft = Draft(abstained=False, citations=(cite("doc_form", "1"),))
    run, as_of = execution(context=LATE, draft=draft), at(datetime(2026, 3, 1, tzinfo=UTC))

    assert score_temporal(run, as_of, [FAMILY], catalog()).value == 1
    assert score_context_dates(run, as_of, [FAMILY], catalog()).value == 0.5


def test_delivered_context_is_checked_even_when_the_output_was_not_read() -> None:
    run = execution(context=LATE, output="{broken", draft=None)
    result = score_context_dates(run, at(datetime(2026, 3, 1, tzinfo=UTC)), [FAMILY], catalog())
    assert result.value == 0.5


@pytest.mark.parametrize(
    ("change", "status", "reason"),
    [
        (
            {"status": ExecutionStatus.FAILED, "failure_code": "timeout"},
            ResultStatus.ERROR,
            "candidate_failed",
        ),
        ({"context": ()}, ResultStatus.NOT_APPLICABLE, "nothing_delivered"),
    ],
)
def test_context_without_a_score_has_its_reason(
    change: dict[str, Any], status: ResultStatus, reason: str
) -> None:
    result = score_context_dates(execution(**change), at(V2_START), [FAMILY], catalog())
    assert (result.status, result.reason_code) == (status, reason)


@pytest.mark.parametrize("change", [{"case_id": "case_other"}, {"split": DatasetSplit.SELECTION}])
def test_context_date_of_another_case_or_split_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        score_context_dates(execution(**change), at(V2_START), [FAMILY], catalog())


def test_a_long_item_name_still_gives_a_finding() -> None:
    run = execution(context=deliver(("c" * 200, [["doc_form", "7"]])))
    assert score_context_dates(run, at(V2_START), [FAMILY], catalog()).value == 0


# --- Ranking of a search ----------------------------------------------------


def rank(*items: tuple[str, list[list[str]]]) -> tuple[RetrievedItem, ...]:
    return tuple(
        RetrievedItem(
            item_id=name, rank=n, score=0.5, evidence=tuple(cite(*part) for part in parts)
        )
        for n, (name, parts) in enumerate(items, start=1)
    )


def search(**change: Any) -> CandidateExecution:
    """A search that delivered no context."""
    fields = {"task": Task.RETRIEVAL, "output": None, "draft": None, "context": ()}
    return execution(**(fields | change))


@pytest.mark.parametrize("newest_first", [False, True])
@pytest.mark.parametrize("case", FIXTURE["delivered"], ids=lambda case: case["name"])
def test_ranking_follows_the_date_rules_of_the_context(
    case: dict[str, Any], newest_first: bool
) -> None:
    as_of = at(datetime.fromisoformat(case["as_of"]))
    result = score_ranking_dates(
        search(retrieved=rank(*case["context"])),
        as_of,
        [FAMILY],
        catalog(newest_first=newest_first),
    )

    assert result.metric_id == "temporal.ranking_validity"
    assert [result.numerator, result.denominator] == case["expected"]
    assert [[f.item_id, f.reason_code] for f in result.findings] == [
        [item_id.replace("context/", "retrieved/"), reason] for item_id, reason in case["findings"]
    ]


def test_ranking_and_context_are_judged_apart() -> None:
    late, current = ("c2", [["doc_form", "2"]]), ("c1", [["doc_form", "1"]])
    as_of = at(datetime(2026, 3, 1, tzinfo=UTC))

    filtered = search(retrieved=rank(current, late), context=deliver(current))
    assert score_ranking_dates(filtered, as_of, [FAMILY], catalog()).value == 0.5
    assert score_context_dates(filtered, as_of, [FAMILY], catalog()).value == 1
    assert score_temporal(filtered, as_of, [FAMILY], catalog()).reason_code == "nothing_used"

    added = search(retrieved=rank(current), context=deliver(current, late))
    assert score_ranking_dates(added, as_of, [FAMILY], catalog()).value == 1
    assert score_context_dates(added, as_of, [FAMILY], catalog()).value == 0.5


def test_ranking_of_a_draft_is_checked_even_when_the_output_was_not_read() -> None:
    run = execution(retrieved=rank(("c1", [["doc_form", "2"]])), output="{broken", draft=None)
    result = score_ranking_dates(run, at(datetime(2026, 3, 1, tzinfo=UTC)), [FAMILY], catalog())
    assert result.value == 0


@pytest.mark.parametrize(
    ("change", "status", "reason"),
    [
        (
            {"status": ExecutionStatus.FAILED, "failure_code": "timeout"},
            ResultStatus.ERROR,
            "candidate_failed",
        ),
        ({"retrieved": ()}, ResultStatus.NOT_APPLICABLE, "nothing_retrieved"),
    ],
)
def test_ranking_without_a_score_has_its_reason(
    change: dict[str, Any], status: ResultStatus, reason: str
) -> None:
    fields = {"retrieved": rank(("c1", [["doc_form", "1"]]))} | change
    run = search(**fields)
    result = score_ranking_dates(run, at(V2_START), [FAMILY], catalog())
    assert (result.status, result.reason_code) == (status, reason)


@pytest.mark.parametrize("change", [{"case_id": "case_other"}, {"split": DatasetSplit.SELECTION}])
def test_ranking_date_of_another_case_or_split_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        score_ranking_dates(search(**change), at(V2_START), [FAMILY], catalog())
