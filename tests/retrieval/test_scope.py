"""No search returns another patient, another tenant or a version from the wrong time."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.adapters.fhir.fixture import FixtureFhirSource
from careevidence.adapters.fhir.reader import ScopedFhirReader
from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.fhir import DocumentFilters, FhirReference, FhirScope, SourcePointer
from careevidence.domain.policy import EvidenceKind, PolicyFamily, PolicyRequirement, PolicyRevision
from careevidence.ingestion.corpus import load_corpus
from careevidence.retrieval.contracts import Hit, Leg, LegResult, SearchQuery
from careevidence.retrieval.fusion import fuse
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    PolicySearchScope,
    PolicySource,
    Visibility,
    superseded_times,
)
from tests.contract.fhir_contract import FIXTURE_DIR, scope_for
from tests.retrieval.builders import ExactRetriever, fixture_chunks, indexed, pointer, sha

pytestmark = pytest.mark.security

START = datetime(2026, 1, 1, tzinfo=UTC)
DAY = timedelta(days=1)
QUERY = SearchQuery("signed referral form")


def day(number: int) -> datetime:
    return START + number * DAY


def patient_scope(as_of: datetime, patient: str = "patient_1") -> PatientSearchScope:
    return PatientSearchScope(FhirScope("actor", "tenant_a", patient), as_of)


@st.composite
def documents(draw: st.DrawFn) -> list[PatientSource]:
    """Versions of several documents across two tenants and two patients, in any order."""
    sources = []
    for number in range(draw(st.integers(1, 5))):
        tenant = draw(st.sampled_from(["tenant_a", "tenant_b"]))
        patient = draw(st.sampled_from(["patient_1", "patient_2"]))
        pointers = [
            pointer(
                f"doc.{number}",
                version,
                day(draw(st.integers(0, 6))),
                draw(st.none() | st.integers(0, 6).map(day)),
            )
            for version in range(1, draw(st.integers(1, 3)) + 1)
        ]
        ends = superseded_times(pointers)
        sources += [
            PatientSource(tenant, patient, p, "letter", ends[p.reference]) for p in pointers
        ]
    return draw(st.permutations(sources))


def expected(sources: list[PatientSource], scope: PatientSearchScope) -> set[FhirReference]:
    """The rule written the long way: newest version known, then dropped if not yet effective."""
    newest: dict[FhirReference, SourcePointer] = {}
    for source in sources:
        found = source.pointer
        if (source.tenant_id, source.patient_id) != ("tenant_a", scope.patient.patient_id):
            continue
        if found.recorded_at > scope.as_of:
            continue
        key = found.reference.unversioned()
        current = newest.get(key)
        if current is None or (current.recorded_at, int(current.reference.version or 0)) < (
            found.recorded_at,
            int(found.reference.version or 0),
        ):
            newest[key] = found
    return {
        p.reference
        for p in newest.values()
        if p.effective_at is None or p.effective_at <= scope.as_of
    }


@given(documents(), st.integers(-1, 7), st.sampled_from(["patient_1", "patient_2"]))
def test_search_returns_exactly_the_authorized_versions(
    sources: list[PatientSource], now: int, patient: str
) -> None:
    scope = patient_scope(day(now), patient)
    items = [indexed(f"chunk_{i}", s) for i, s in enumerate(sources)]
    retriever = ExactRetriever[PatientSearchScope](items)
    legs = [retriever.search(scope, QUERY, leg, 100) for leg in Leg]
    found = {c.item.source.pointer.reference for c in fuse(legs, limit=100)}
    assert found == expected(sources, scope)


@given(documents(), st.integers(-1, 7))
def test_a_result_holding_one_forbidden_hit_is_refused(
    sources: list[PatientSource], now: int
) -> None:
    scope = patient_scope(day(now))
    allowed = expected(sources, scope)
    for index, source in enumerate(sources):
        mine = (source.tenant_id, source.patient_id) == ("tenant_a", "patient_1")
        hits = (Hit(indexed(f"chunk_{index}", source), 1.0),)
        if mine and source.pointer.reference in allowed:
            assert LegResult(scope, QUERY, Leg.DENSE, "test", "index_1", hits).hits == hits
        else:
            with pytest.raises(UpstreamDataError):
                LegResult(scope, QUERY, Leg.DENSE, "test", "index_1", hits)


def test_visible_documents_match_the_fhir_reader_for_every_fixture_patient() -> None:
    corpus = load_corpus(FIXTURE_DIR / "fhir")
    reader = ScopedFhirReader(FixtureFhirSource(corpus))
    items = fixture_chunks(corpus)
    moments = sorted(
        {
            moment
            for item in items
            if isinstance(item.source, PatientSource)
            for base in (item.source.pointer.recorded_at, item.source.pointer.effective_at)
            if base is not None
            for moment in (base - timedelta(microseconds=1), base)
        }
    )
    checked = 0
    for bundle in corpus.bundles:
        if bundle.patient_id is None:
            continue
        owner = scope_for(bundle.patient_id, bundle.tenant_id)
        for as_of in moments:
            listed = reader.list_documents(owner, bundle.patient_id, DocumentFilters(as_of))
            scope = PatientSearchScope(owner, as_of)
            visible = {
                i.source.pointer.reference
                for i in items
                if scope.visibility(i.source) in {Visibility.VISIBLE, Visibility.UNDATED}
            }
            assert visible == {v.pointer.reference for v in listed}
            checked += len(visible)
    assert checked > 0


def test_older_version_recorded_at_the_same_instant_is_never_visible() -> None:
    first, second = pointer("doc.1", 9, START, START), pointer("doc.1", 10, START, START)
    ends = superseded_times([second, first])
    old = PatientSource("tenant_a", "patient_1", first, "letter", ends[first.reference])
    new = PatientSource("tenant_a", "patient_1", second, "letter", ends[second.reference])
    assert patient_scope(START).visibility(old) is Visibility.OUT_OF_TIME
    assert patient_scope(START).visibility(new) is Visibility.VISIBLE


def test_unassigned_patient_gets_no_scope() -> None:
    actor = ActorContext("actor", "tenant_a", frozenset({Role.ADMIN}), frozenset({"patient_1"}))
    assert PatientSearchScope.for_actor(actor, "patient_1", START).patient.patient_id == "patient_1"
    with pytest.raises(NotFoundError):
        PatientSearchScope.for_actor(actor, "patient_2", START)


def test_query_filters_are_checked_on_every_hit() -> None:
    encounter = FhirReference.parse("Encounter/enc.1")
    source = PatientSource(
        "tenant_a",
        "patient_1",
        pointer("doc.1", 1, START, START),
        "letter",
        encounters=frozenset({encounter}),
    )
    hits = (Hit(indexed("chunk_1", source), 1.0),)

    def run(query: SearchQuery) -> LegResult:
        return LegResult(patient_scope(START), query, Leg.LEXICAL, "test", "index_1", hits)

    assert run(SearchQuery("x", document_type="letter", encounter=encounter)).hits == hits
    for query in (
        SearchQuery("x", document_type="order"),
        SearchQuery("x", encounter=FhirReference.parse("Encounter/enc.2")),
    ):
        with pytest.raises(UpstreamDataError):
            run(query)


def test_refusal_does_not_reveal_the_foreign_record() -> None:
    foreign = PatientSource("tenant_b", "patient_2", pointer("doc.7", 1, START, START), "letter")
    hits = (Hit(indexed("chunk_1", foreign), 1.0),)
    with pytest.raises(UpstreamDataError) as caught:
        LegResult(patient_scope(START), QUERY, Leg.LEXICAL, "test", "index_1", hits)
    assert not any(word in str(caught.value) for word in ("tenant_b", "patient_2", "doc.7"))


def _revision(name: str, start: datetime | None, end: datetime | None) -> PolicyRevision:
    requirement = PolicyRequirement("letter", "A letter.", EvidenceKind.REFERRAL)
    return PolicyRevision(name, start, end, (requirement,))


POLICY = PolicyFamily(
    "policy-x",
    "Fictional policy",
    (_revision("v1", day(0), day(5)), _revision("v2", day(5), None), _revision("v3", None, None)),
)


@pytest.mark.parametrize(("now", "revision"), [(0, "v1"), (4, "v1"), (5, "v2")])
def test_policy_scope_sees_only_the_revision_in_force(now: int, revision: str) -> None:
    scope = PolicySearchScope.resolve(POLICY, day(now))
    sources = [
        PolicySource("policy-x", r.revision, "s1", sha("x"), r.effective_from, r.effective_to)
        for r in POLICY.revisions
    ]
    visible = [s.revision for s in sources if scope.visibility(s) is Visibility.VISIBLE]
    assert visible == [revision]


def test_policy_scope_does_not_fall_back_to_another_revision() -> None:
    with pytest.raises(NotFoundError):
        PolicySearchScope.resolve(POLICY, day(-1))


def test_policy_dates_are_checked_even_when_the_revision_name_matches() -> None:
    scope = PolicySearchScope("policy-x", "v1", day(5))
    for start, end in [(day(0), day(5)), (day(6), None), (None, None)]:
        source = PolicySource("policy-x", "v1", "s1", sha("x"), start, end)
        assert scope.visibility(source) is Visibility.OUT_OF_TIME


def test_another_revision_is_refused_even_when_its_dates_apply() -> None:
    scope = PolicySearchScope("policy-x", "v1", day(1))
    overlapping = PolicySource("policy-x", "v2", "s1", sha("x"), day(0))
    assert scope.visibility(overlapping) is Visibility.OUT_OF_TIME


def test_patient_and_policy_sources_never_mix() -> None:
    policy = PolicySource("policy-x", "v1", "s1", sha("x"), day(0))
    record = PatientSource("tenant_a", "patient_1", pointer("doc.1", 1, day(0), day(0)), "letter")
    assert patient_scope(day(1)).visibility(policy) is Visibility.FOREIGN
    policy_scope = PolicySearchScope("policy-x", "v1", day(1))
    assert policy_scope.visibility(record) is Visibility.FOREIGN
    assert policy_scope.visibility(replace(policy, policy_id="other")) is Visibility.FOREIGN


def test_versions_of_different_documents_cannot_share_a_timeline() -> None:
    one, two = pointer("doc.1", 1, START, None), pointer("doc.2", 1, START, None)
    for versions in ([one, two], [one, one]):
        with pytest.raises(ValidationError):
            superseded_times(versions)
    assert superseded_times([]) == {}
