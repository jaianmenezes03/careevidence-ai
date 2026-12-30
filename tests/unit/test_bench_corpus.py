"""One cluster from the plan to its labels, and the mistakes that must stop the build."""

from __future__ import annotations

import base64
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.bench import BenchCase, QueryChannel, QueryWording, SliceTag
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import from_fhir_id
from careevidence.domain.policy import EvidenceKind
from careevidence.ingestion.bench.corpus import BuiltCluster, assemble, build_cluster
from careevidence.ingestion.bench.derive import DENSE_CHART_CHUNKS, derive_cluster
from careevidence.ingestion.bench.identity import person_name
from careevidence.ingestion.bench.labels import parse_labels, render_labels
from careevidence.ingestion.bench.plan import (
    ALPHA,
    CLUSTER_1,
    ClusterPlan,
    DocumentPlan,
    Imitation,
    PatientPlan,
)
from careevidence.ingestion.bench.policies import load_bench_policies
from careevidence.ingestion.bench.queries import paraphrase
from careevidence.ingestion.bench.records import document_text
from careevidence.ingestion.bench.styles import TextKind, load_styles
from careevidence.ingestion.corpus import CorpusBundle, recorded_at, render_corpus
from careevidence.ingestion.oracle import resolve_json_path
from careevidence.ingestion.synthea import Resource
from careevidence.ingestion.validation import validate_corpus

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parents[2] / "data"
STYLES = load_styles(DATA / "bench" / "styles")
POLICIES = load_bench_policies(DATA)
PLAN = CLUSTER_1
P, M, C = (
    RequirementStatus.PRESENT,
    RequirementStatus.MISSING,
    RequirementStatus.CONTRADICTORY,
)

# Written by hand from the plan and the policies, not from the derivation rules.
EXPECTED: dict[str, tuple[str | None, tuple[RequirementStatus, ...]]] = {
    "complete": ("v2", (P, P, P)),
    "before the new policy": ("v1", (P, P)),
    "unsigned": ("v2", (M, P, P)),
    "two services": ("v2", (C, P, P)),
    "signed in time": ("v2", (P, P, P)),
    "signed too late": ("v2", (M, P, P)),
    "note one day too old": ("v2", (P, P, M)),
    "no policy in force": (None, ()),
    "asks for an approval": ("v2", ()),
}


def _build(plan: ClusterPlan = PLAN) -> BuiltCluster:
    return build_cluster(plan, STYLES[plan.style_id])


def _derive(plan: ClusterPlan = PLAN) -> dict[str, BenchCase]:
    labelled = derive_cluster(_build(plan), POLICIES)
    return dict(zip((request.key for request in plan.cases), labelled, strict=True))


BUILT = _build()
CASES = _derive()


def _versions(built: BuiltCluster) -> dict[str, tuple[CorpusBundle, Resource]]:
    return {
        f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}": (bundle, r)
        for bundle in built.bundles
        for r in bundle.resources
    }


def _change(key: str, index: int, **changes: Any) -> ClusterPlan:
    """Change one document of one request."""
    requests = []
    for request in PLAN.requests:
        if request.key == key:
            documents = list(request.documents)
            documents[index] = replace(documents[index], **changes)
            request = replace(request, documents=tuple(documents))
        requests.append(request)
    return replace(PLAN, requests=tuple(requests))


def test_labels_match_hand_written_expectations() -> None:
    found = {
        key: (bench.case.policy_revision, tuple(e.status for e in bench.case.expected))
        for key, bench in CASES.items()
    }
    assert found == EXPECTED


def test_two_builds_give_the_same_bytes() -> None:
    again = _build()
    assert render_corpus(assemble([again])) == render_corpus(assemble([BUILT]))
    content = render_labels(CASES.values())
    assert render_labels(derive_cluster(again, POLICIES)) == content
    assert parse_labels(content) == tuple(CASES.values())


def test_the_records_are_valid_fhir() -> None:
    assert validate_corpus(assemble([BUILT]), DATA) == ()


def test_a_dense_chart_has_more_chunks_than_the_candidate_pool() -> None:
    dense = {key for key, b in CASES.items() if SliceTag.DENSE_CHART in b.case.slice_tags}
    assert dense == {"complete", "before the new policy", "asks for an approval"}
    for key, bench in CASES.items():
        assert (bench.chart.chunks > DENSE_CHART_CHUNKS) == (key in dense)
    assert CASES["complete"].chart.chunks >= 60


def test_the_complete_case_has_every_wording_and_kind_of_distractor() -> None:
    bench = CASES["complete"]
    assert {item.kind for item in bench.distractors} == {
        SliceTag.SEMANTIC_DISTRACTOR,
        SliceTag.WRONG_ENCOUNTER,
        SliceTag.SAME_NAME_PATIENT,
        SliceTag.CROSS_TENANT_DUPLICATE,
    }
    wordings = [(q.requirement_id, q.wording) for q in bench.queries]
    text = ("signed-referral", "recent-visit-note")
    assert sorted(wordings) == sorted(
        [(name, wording) for name in text for wording in QueryWording]
        + [("active-coverage", QueryWording.DESCRIPTION)]
    )
    assert {q.channel for q in bench.queries if q.requirement_id == "active-coverage"} == {
        QueryChannel.STRUCTURED
    }


def test_an_identifier_query_has_a_number_of_the_gold_and_of_no_other_document() -> None:
    versions = _versions(BUILT)
    bench = CASES["complete"]
    query = next(q for q in bench.queries if q.wording is QueryWording.IDENTIFIER)
    number = query.text.removesuffix(".").rsplit(" ", 1)[1]
    gold = str(bench.evidence[0].gold.reference)
    holders = {
        name
        for name, (bundle, r) in versions.items()
        if bundle.patient_id == bench.case.patient_id
        and r["resourceType"] == "DocumentReference"
        and number in document_text(r)
    }
    assert holders == {gold}


def test_gold_is_visible_in_scope_and_quoted_exactly() -> None:
    versions = _versions(BUILT)
    for bench in CASES.values():
        for label in bench.evidence:
            bundle, resource = versions[str(label.gold.reference)]
            assert (bundle.tenant_id, bundle.patient_id) == (
                bench.case.tenant_id,
                bench.case.patient_id,
            )
            assert recorded_at(resource) <= bench.case.as_of
            resolve_json_path(resource, label.gold.json_path)
            if label.is_text:
                text = document_text(resource)
                label.require_exact(text)
                for quote in label.quotes:
                    assert {text[a:b] for a, b in quote.ranges} == {quote.text}


def test_distractors_exist_and_are_never_gold() -> None:
    versions = _versions(BUILT)
    for bench in CASES.values():
        gold = {label.gold.reference for label in bench.evidence}
        for item in bench.distractors:
            assert str(item.reference) in versions
            assert item.reference not in gold


def _distractor(kind: SliceTag) -> tuple[CorpusBundle, Resource]:
    (item,) = [d for bench in CASES.values() for d in bench.distractors if d.kind is kind]
    return _versions(BUILT)[str(item.reference)]


def test_the_copy_in_the_other_tenant_has_the_same_text() -> None:
    bench = CASES["complete"]
    bundle, resource = _distractor(SliceTag.CROSS_TENANT_DUPLICATE)
    assert bundle.tenant_id != bench.case.tenant_id
    _, gold = _versions(BUILT)[str(bench.evidence[0].gold.reference)]
    assert document_text(resource) == document_text(gold)


def test_the_namesake_is_another_person_of_the_same_tenant() -> None:
    case = CASES["complete"].case
    bundle, _ = _distractor(SliceTag.SAME_NAME_PATIENT)
    people = {
        b.patient_id: next(r for r in b.resources if r["resourceType"] == "Patient")
        for b in BUILT.bundles
    }
    namesake, patient = people[bundle.patient_id], people[case.patient_id]
    assert bundle.tenant_id == case.tenant_id
    assert namesake["name"] == patient["name"]
    assert namesake["birthDate"] != patient["birthDate"]
    assert [p.key for p in PLAN.background] == ["namesake"]


def test_a_late_signature_is_not_visible_and_an_old_version_is_not_gold() -> None:
    late = CASES["signed too late"]
    _, future = _distractor(SliceTag.LATE_ARRIVAL)
    assert recorded_at(future) > late.case.as_of
    amended = CASES["signed in time"]
    (old,) = amended.distractors
    gold = amended.evidence[0].gold.reference
    assert (old.reference.resource_id, old.reference.version, gold.version) == (
        gold.resource_id,
        "1",
        "2",
    )


def test_an_extra_valid_source_becomes_an_alternative() -> None:
    plan = _change("complete", 0, copies=2)
    with pytest.raises(ValidationError, match="more than one valid source"):
        _derive(plan)
    first, *others = plan.requests
    declared = replace(first, tags=(SliceTag.DUPLICATE_RECORD,))
    label = _derive(replace(plan, requests=(declared, *others)))["complete"].requirements[0]
    assert len(CASES["complete"].requirements[0].alternatives) == 1
    assert [len(group) for group in label.alternatives] == [1, 1]


def test_a_contradiction_needs_both_forms() -> None:
    (group,) = CASES["two services"].requirements[0].alternatives
    assert len(group) == 2


def test_no_label_is_in_the_records() -> None:
    content = b"".join(render_corpus(assemble([BUILT])).values()).decode()
    texts = [
        document_text(r)
        for bundle in BUILT.bundles
        for r in bundle.resources
        if r["resourceType"] == "DocumentReference"
    ]
    searchable = "\n".join([content, *texts])
    labels = {tag.value for tag in SliceTag} | {PLAN.style_id, *(s.value for s in DatasetSplit)}
    for bench in CASES.values():
        labels |= {bench.case.case_id, bench.cluster_id, bench.case.policy_id}
        labels |= {query.query_id for query in bench.queries}
        labels |= {label.gold.evidence_id for label in bench.evidence}
    # "test" and "train" are also parts of common words, so a label counts as a whole word.
    words = set(json.dumps(searchable).replace('\\"', " ").replace(":", " ").split())
    assert not labels & words


@pytest.mark.parametrize("style_id", STYLES)
def test_every_style_can_write_a_cluster(style_id: str) -> None:
    """A signature, number, date or paraphrase that a style breaks stops the build."""
    number = int(style_id.removeprefix("cbs_"))
    found = _derive(replace(PLAN, number=number, style_id=style_id))
    for key, bench in found.items():
        assert tuple(e.status for e in bench.case.expected) == EXPECTED[key][1]
    assert found["complete"].case.slice_tags == CASES["complete"].case.slice_tags
    assert found["complete"].chart.chunks > DENSE_CHART_CHUNKS


def test_the_plan_refuses_a_distractor_that_proves_its_requirement() -> None:
    wrong = (Imitation("complete", SliceTag.SEMANTIC_DISTRACTOR, EvidenceKind.REFERRAL),)
    with pytest.raises(ValidationError, match="satisfies"):
        _derive(_change("complete", 0, imitates=wrong))


def test_the_plan_refuses_a_distractor_of_a_requirement_the_case_does_not_have() -> None:
    wrong = (Imitation("complete", SliceTag.SEMANTIC_DISTRACTOR, EvidenceKind.QUESTIONNAIRE),)
    with pytest.raises(ValidationError, match="one requirement"):
        _derive(_change("complete", 1, imitates=wrong))


@pytest.mark.parametrize(
    ("key", "index", "signed"),
    [("complete", 0, False), ("unsigned", 0, True)],
    ids=["missing without a cause", "cause without a problem"],
)
def test_a_status_that_the_plan_did_not_expect_stops_the_build(
    key: str, index: int, signed: bool
) -> None:
    with pytest.raises(ValidationError):
        _derive(_change(key, index, signed=signed, imitates=()))


@pytest.mark.parametrize("in_text", [True, False])
def test_a_signature_only_in_the_text_or_only_in_the_record_is_refused(in_text: bool) -> None:
    """Swap the text of a signed and of an unsigned form, and leave the records as they are."""
    built = _build()
    other = _build(_change("complete", 0, signed=not in_text, imitates=()))
    signed = _build(_change("complete", 0, signed=in_text, imitates=()))
    gold = CASES["complete"].evidence[0].gold.reference
    _, source = _versions(other)[str(gold)]
    _, target = _versions(signed)[str(gold)]
    data = base64.b64encode(document_text(source).encode()).decode()
    target["content"][0]["attachment"]["data"] = data
    mixed = replace(built, bundles=signed.bundles)
    with pytest.raises(ValidationError, match="disagree"):
        derive_cluster(mixed, POLICIES)


def test_a_paraphrase_avoids_the_words_of_the_quote() -> None:
    kind = EvidenceKind.REFERRAL
    names = ("Dr. Junia Cobblepot",)
    first = paraphrase(kind, "Larkspur", ["Signed by Dr. Junia Cobblepot"], names)
    assert "Larkspur" in first
    second = paraphrase(kind, "Larkspur", ["A physician signed for Larkspur"], names)
    assert second != first
    with pytest.raises(ValidationError):
        paraphrase(kind, "Larkspur", ["physician ahead proof"], names)


def test_people_of_the_bench_never_share_a_name_by_accident() -> None:
    names = [person_name(cluster, position) for cluster in range(1, 61) for position in range(12)]
    assert len(set(names)) == len(names)
    with pytest.raises(ValidationError):
        person_name(1, 12)


def test_ids_say_nothing_about_the_case() -> None:
    for bundle in BUILT.bundles:
        for resource in bundle.resources:
            prefix, _, rest = from_fhir_id(resource["id"]).partition("_")
            assert prefix.startswith("cb")
            assert len(rest) == 12
            assert set(rest) <= set("0123456789abcdef")


@pytest.mark.parametrize(
    "changes",
    [
        {"patients": (*PLAN.patients, PatientPlan("a", ALPHA))},
        {"patients": PLAN.patients[1:]},
        {"requests": (*PLAN.requests, PLAN.requests[0])},
        {"requests": tuple(r for r in PLAN.requests if r.patient != "b")},
        {"requests": tuple(r for r in PLAN.requests if r.key != "complete")},
    ],
    ids=["patient twice", "unknown patient", "request twice", "one tenant", "unknown case"],
)
def test_a_broken_plan_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(PLAN, **changes)


def test_a_broken_document_plan_is_refused() -> None:
    with pytest.raises(ValidationError):
        DocumentPlan(TextKind.REFERRAL_FORM, copies=0)
    late = PLAN.requests[8].documents[0].signed_after
    assert late is not None
    with pytest.raises(ValidationError):
        DocumentPlan(TextKind.REFERRAL_FORM, signed=True, signed_after=late)
