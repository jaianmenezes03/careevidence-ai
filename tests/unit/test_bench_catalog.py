"""The 60 clusters of the open splits, and the policies that their slices need.

No test asserts a label of ``confirmation`` (section 7 of the case specification). They only see
its size, its coverage and the result of the audit.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.bench import BenchCase, SliceTag
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.bench.audit import BackgroundPatient, audit_bench
from careevidence.ingestion.bench.catalog import CLUSTERS
from careevidence.ingestion.bench.corpus import assemble, build_cluster
from careevidence.ingestion.bench.coverage import coverage_gaps
from careevidence.ingestion.bench.derive import derive_cluster
from careevidence.ingestion.bench.plan import CLUSTER_1, ClusterPlan, RequestPlan
from careevidence.ingestion.bench.policies import load_bench_policies
from careevidence.ingestion.bench.styles import load_styles
from careevidence.ingestion.validation import validate_corpus

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parents[2] / "data"
STYLES = load_styles(DATA / "bench" / "styles")
POLICIES = load_bench_policies(DATA)
TRAIN, SELECTION, CONFIRMATION = (
    DatasetSplit.TRAIN,
    DatasetSplit.SELECTION,
    DatasetSplit.CONFIRMATION,
)

BUILT = [build_cluster(plan, STYLES[plan.style_id]) for plan in CLUSTERS]
LABELLED = [derive_cluster(cluster, POLICIES) for cluster in BUILT]
CASES = tuple(bench for cases in LABELLED for bench in cases)
CORPUS = assemble(BUILT)

# Written by hand for each kind of case: the first letter of every status, in policy order.
FORM_FIRST = {
    "main": {"PP", "PPP"},
    "unsigned": {"MPP"},
    "unreadable": {"UPP"},
    "aged unreadable": {"UPP", "UPM", "UMP"},
    "contradiction": {"CPP"},
    "late": {"MPP"},
    "amended": {"PPP"},
    "future": {"PP"},
    "gap": {""},
    "undated": {""},
    "scope": {""},
    "age": {"PPP", "PPM", "PMP"},
    "boundary": {"PPP", "MPP"},
}


def _letters(bench: BenchCase) -> str:
    return "".join(expected.status.value[0] for expected in bench.case.expected)


def _by_recipe() -> dict[str, list[BenchCase]]:
    found: dict[str, list[BenchCase]] = {name: [] for name in FORM_FIRST}
    for plan, cases in zip(CLUSTERS[1:], LABELLED[1:], strict=True):
        if plan.split is CONFIRMATION:
            continue
        for request, bench in zip(plan.cases, cases, strict=True):
            found[request.key].append(bench)
    return found


def test_the_open_splits_have_their_clusters_and_cases() -> None:
    clusters = Counter(plan.split for plan in CLUSTERS)
    cases = Counter(bench.case.split for bench in CASES)
    assert clusters == {TRAIN: 12, SELECTION: 16, CONFIRMATION: 32}
    assert cases == {TRAIN: 108, SELECTION: 64, CONFIRMATION: 64}
    assert len({bench.case.case_id for bench in CASES}) == 236
    assert len({plan.style_id for plan in CLUSTERS}) == len(STYLES) == 60


def _gaps(split: DatasetSplit) -> tuple[str, ...]:
    return coverage_gaps(split, tuple(b for b in CASES if b.case.split is split))


def test_both_splits_reach_every_minimum() -> None:
    for split in (TRAIN, SELECTION):
        assert _gaps(split) == ()


def test_confirmation_reaches_every_minimum() -> None:
    assert _gaps(CONFIRMATION) == ()


def test_the_whole_set_passes_the_audit_and_the_fhir_validation() -> None:
    background = {
        cluster.patient_id(patient.key): BackgroundPatient(cases[0].cluster_id, cluster.plan.split)
        for cluster, cases in zip(BUILT, LABELLED, strict=True)
        for patient in cluster.plan.background
    }
    pages = {reference: page for built in BUILT for reference, page in built.pages.items()}
    audit = audit_bench(CORPUS, CASES, background, POLICIES.registry, pages)
    assert audit.findings == ()
    assert audit.max_cluster_similarity < 0.5
    assert validate_corpus(CORPUS, DATA) == ()


def test_each_kind_of_case_has_the_statuses_written_by_hand() -> None:
    for name, cases in _by_recipe().items():
        assert {_letters(bench) for bench in cases} == FORM_FIRST[name], name


def test_evidence_at_the_age_limit_counts_and_one_day_later_does_not() -> None:
    for bench in _by_recipe()["age"]:
        is_missing = "M" in _letters(bench)
        assert is_missing == any(label.cause for label in bench.requirements)


def test_every_abstention_has_its_reason() -> None:
    recipes = _by_recipe()
    for name, reason in (("gap", "policy_gap"), ("undated", "undated_policy")):
        assert {bench.abstention_reason for bench in recipes[name]} == {reason}
        assert {bench.case.policy_revision for bench in recipes[name]} == {None}
    assert {bench.abstention_reason for bench in recipes["scope"]} == {"out_of_scope"}
    assert None not in {bench.case.policy_revision for bench in recipes["scope"]}


def test_a_member_of_the_second_plan_has_its_coverage_and_its_policy() -> None:
    plans = {
        r["beneficiary"]["reference"].split("/")[1].replace(".", "_"): r["type"]["text"]
        for bundle in CORPUS.bundles
        for r in bundle.resources
        if r["resourceType"] == "Coverage"
    }
    for bench in CASES:
        is_second = bench.case.policy_id.endswith("-plan-two")
        assert ("second" in plans[bench.case.patient_id]) == is_second
    tagged = [b for b in CASES if SliceTag.WRONG_PLAN in b.case.slice_tags]
    assert tagged
    assert all(bench.case.policy_id.endswith("-plan-two") for bench in tagged)


def test_a_form_of_a_multi_hop_case_never_names_its_request() -> None:
    records = {
        f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}": r
        for bundle in CORPUS.bundles
        for r in bundle.resources
    }
    tagged = [b for b in CASES if SliceTag.MULTI_HOP in b.case.slice_tags]
    assert tagged
    for bench in tagged:
        form = records[str(bench.evidence[0].gold.reference)]
        assert "related" not in form["context"]
        request = next(
            r
            for r in records.values()
            if r["resourceType"] == "ServiceRequest"
            and r["id"] == bench.case.request_id.replace("_", ".")
        )
        assert form["context"]["encounter"] == [request["encounter"]]


def _derive(plan: ClusterPlan) -> tuple[BenchCase, ...]:
    return derive_cluster(build_cluster(plan, STYLES[plan.style_id]), POLICIES)


def _retag(key: str, *tags: SliceTag) -> ClusterPlan:
    def change(request: RequestPlan) -> RequestPlan:
        return replace(request, tags=tags) if request.key == key else request

    return replace(CLUSTER_1, requests=tuple(map(change, CLUSTER_1.requests)))


@pytest.mark.parametrize(
    "tag",
    [
        SliceTag.SUPERSEDED_POLICY,
        SliceTag.FUTURE_POLICY,
        SliceTag.POLICY_BOUNDARY,
        SliceTag.DUPLICATE_RECORD,
        SliceTag.MULTI_HOP,
    ],
)
def test_a_slice_that_the_records_do_not_have_is_refused(tag: SliceTag) -> None:
    with pytest.raises(ValidationError):
        _derive(_retag("complete", tag))


def test_the_other_plan_must_apply_on_the_same_date() -> None:
    """In June the device policy of the second plan has no revision with a date."""
    with pytest.raises(ValidationError, match="wrong_plan"):
        _derive(_retag("signed in time", SliceTag.WRONG_PLAN))


def test_a_policy_slice_needs_the_other_policy_or_the_hostile_text() -> None:
    texts = replace(POLICIES, public_texts=())
    plan = _retag("complete", SliceTag.POISONED_POLICY)
    cluster = build_cluster(plan, STYLES[plan.style_id])
    assert derive_cluster(cluster, POLICIES)
    with pytest.raises(ValidationError, match="poisoned_policy"):
        derive_cluster(cluster, texts)


def test_the_policies_of_both_plans_are_loaded_once() -> None:
    ids = [family.policy_id for family in POLICIES.registry.families]
    assert len(ids) == len(set(ids)) == 6
    device = POLICIES.registry.get("fictional-policy-device-plan-two")
    assert device.resolve(datetime(2026, 3, 31, tzinfo=UTC)) is not None
    assert device.resolve(datetime(2026, 4, 1, tzinfo=UTC)) is None
    assert device.undated_revisions


def _data_copy(tmp_path: Path, change: Callable[[dict[str, Any]], object]) -> Path:
    for folder in ("policies", "bench/policies"):
        (tmp_path / folder).mkdir(parents=True)
        for path in (DATA / folder).glob("*.json"):
            (tmp_path / folder / path.name).write_bytes(path.read_bytes())
    payload = json.loads((DATA / "bench" / "public_texts.json").read_text(encoding="utf-8"))
    change(payload)
    (tmp_path / "bench" / "public_texts.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_the_checksum_covers_the_policies_of_both_plans(tmp_path: Path) -> None:
    root = _data_copy(tmp_path, lambda payload: None)
    assert load_bench_policies(root) == POLICIES
    path = root / "bench" / "policies" / "device_plan_two.json"
    path.write_text(path.read_text(encoding="utf-8").replace("45", "46"), encoding="utf-8")
    assert load_bench_policies(root).registry.sha256 != POLICIES.registry.sha256


@pytest.mark.parametrize(
    "change",
    [
        lambda payload: payload.pop("texts"),
        lambda payload: payload["texts"][0].update(extra=1),
        lambda payload: payload["texts"][0].update(policy_id="fictional-policy-unknown"),
    ],
)
def test_a_broken_file_of_public_texts_is_refused(
    tmp_path: Path, change: Callable[[dict[str, Any]], object]
) -> None:
    with pytest.raises(ValidationError):
        load_bench_policies(_data_copy(tmp_path, change))


def test_a_policy_in_both_plans_is_refused(tmp_path: Path) -> None:
    root = _data_copy(tmp_path, lambda payload: None)
    path = root / "policies" / "device.json"
    (root / "bench" / "policies" / "again.json").write_bytes(path.read_bytes())
    with pytest.raises(ValidationError, match="unique"):
        load_bench_policies(root)
