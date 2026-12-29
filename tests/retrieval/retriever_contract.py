"""Behavior every search engine must have, whatever is behind it.

Subclass ``RetrieverContract`` and give fixtures that hold ``patient_world()``, ``policy_world()``
and the H1 chunks. ``scope.visibility`` is the rule here; ``test_scope`` proves it against the
FHIR reader.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Protocol

import pytest

from careevidence.domain.documents import RowSpan
from careevidence.domain.fhir import FhirReference, FhirScope
from careevidence.retrieval.contracts import IndexedChunk, Leg, LegResult, SearchQuery
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    PolicySearchScope,
    PolicySource,
    SearchScope,
    Source,
    Visibility,
)
from tests.retrieval.builders import indexed, pointer, sha

NOW = datetime(2026, 6, 1, 12, tzinfo=UTC)
TICK = timedelta(microseconds=1)
DAY = timedelta(days=1)
QUERY = SearchQuery("signed referral")
VISIT = FhirReference.parse("Encounter/enc.1")
OWNERS = (("tenant_a", "patient_1"), ("tenant_a", "patient_2"), ("tenant_b", "patient_1"))


class Engine[S: (PatientSearchScope, PolicySearchScope)](Protocol):
    def search(self, scope: S, query: SearchQuery, leg: Leg, limit: int) -> LegResult: ...

    def siblings(self, scope: SearchScope, parent_id: str) -> Sequence[IndexedChunk]: ...


def patient_world() -> list[IndexedChunk]:
    """The same documents, with the same text, for each owner. Every date rule has a case."""
    items: list[IndexedChunk] = []
    for tenant, patient in OWNERS:
        name = f"{tenant}_{patient}"

        def source(
            document: str,
            version: int = 1,
            recorded: datetime = NOW,
            effective: datetime | None = NOW - DAY,
            tenant: str = tenant,
            patient: str = patient,
        ) -> PatientSource:
            found = pointer(document, version, recorded, effective)
            return PatientSource(tenant, patient, found, "letter")

        versions = {
            "old": replace(source("doc.1", 1, NOW - DAY), superseded_at=NOW),
            "new": source("doc.1", 2),
            "undated": source("doc.2", effective=None),
            "later": source("doc.3", effective=NOW + TICK),
            "visit": replace(source("doc.4"), document_type="note", encounters=frozenset({VISIT})),
        }
        items += [indexed(f"{name}_{key}", value) for key, value in versions.items()]
        family = source("doc.5")
        for order in range(3):
            item = indexed(f"{name}_part_{order}", family, f"signed referral part {order}")
            chunk = replace(item.chunk, parent_id=f"{name}_family", sibling_order=order)
            items.append(replace(item, chunk=chunk))
        table = replace(items[-1].chunk, sources=(RowSpan("block_2", 1, 4),))
        items[-1] = replace(items[-1], chunk=table)
    return items


def policy_world() -> list[IndexedChunk]:
    def source(policy: str, revision: str, start: datetime | None, end: datetime | None) -> Source:
        return PolicySource(policy, revision, "imaging", sha(policy + revision), start, end)

    return [
        indexed("policy_past", source("policy_1", "r1", NOW - DAY, NOW)),
        indexed("policy_now", source("policy_1", "r2", NOW, NOW + DAY)),
        indexed("policy_open", source("policy_2", "r1", NOW, None)),
        indexed("policy_undated", source("policy_2", "r2", None, None)),
    ]


def visible(
    items: Iterable[IndexedChunk], scope: SearchScope, query: SearchQuery = QUERY
) -> set[IndexedChunk]:
    allowed = {Visibility.VISIBLE, Visibility.UNDATED}
    return {i for i in items if scope.visibility(i.source) in allowed and query.matches(i.source)}


def patient_scope(tenant: str, patient: str, as_of: datetime = NOW) -> PatientSearchScope:
    return PatientSearchScope(FhirScope("actor", tenant, patient), as_of)


def found(result: LegResult) -> set[IndexedChunk]:
    return {hit.item for hit in result.hits}


class RetrieverContract:
    @pytest.mark.parametrize("leg", Leg)
    @pytest.mark.parametrize("owner", [*OWNERS, ("tenant_b", "patient_2")])
    def test_only_the_versions_visible_at_each_instant_are_found(
        self, patients: Engine[PatientSearchScope], owner: tuple[str, str], leg: Leg
    ) -> None:
        for base in (NOW - DAY, NOW, NOW + TICK):
            for as_of in (base - TICK, base, base + TICK):
                scope = patient_scope(*owner, as_of)
                result = patients.search(scope, QUERY, leg, 100)
                assert found(result) == visible(patient_world(), scope)

    @pytest.mark.parametrize("leg", Leg)
    def test_query_filters_are_applied(
        self, patients: Engine[PatientSearchScope], leg: Leg
    ) -> None:
        scope = patient_scope("tenant_a", "patient_1")
        other = FhirReference.parse("Encounter/enc.2")
        for query, count in (
            (replace(QUERY, document_type="note"), 1),
            (replace(QUERY, encounter=VISIT), 1),
            (replace(QUERY, encounter=other), 0),
            (replace(QUERY, document_type="letter", encounter=VISIT), 0),
        ):
            hits = found(patients.search(scope, query, leg, 100))
            assert hits == visible(patient_world(), scope, query)
            assert len(hits) == count

    @pytest.mark.parametrize("leg", Leg)
    def test_only_the_policy_revision_in_force_is_found(
        self, policies: Engine[PolicySearchScope], leg: Leg
    ) -> None:
        for policy, revision in (("policy_1", "r1"), ("policy_1", "r2"), ("policy_2", "r1")):
            for as_of in (NOW - TICK, NOW, NOW + DAY - TICK, NOW + DAY):
                scope = PolicySearchScope(policy, revision, as_of)
                hits = found(policies.search(scope, QUERY, leg, 100))
                assert hits == visible(policy_world(), scope)
        undated = PolicySearchScope("policy_2", "r2", NOW)
        assert policies.search(undated, QUERY, leg, 100).hits == ()
        typed = replace(QUERY, document_type="letter")
        now = PolicySearchScope("policy_1", "r2", NOW)
        assert policies.search(now, typed, leg, 100).hits == ()

    @pytest.mark.parametrize("leg", Leg)
    def test_a_smaller_limit_gives_the_start_of_the_same_ranking(
        self, patients: Engine[PatientSearchScope], leg: Leg
    ) -> None:
        scope = patient_scope("tenant_a", "patient_1")
        every = patients.search(scope, QUERY, leg, 100).hits
        assert len(every) > 3
        assert patients.search(scope, QUERY, leg, 3).hits == every[:3]

    @pytest.mark.security
    @pytest.mark.parametrize(
        "text",
        [
            "*",
            "refer*",
            "tenant_id:tenant_b",
            '{"match_all": {}}',
            "_exists_:text",
            "/re.*/",
            "~",
        ],
    )
    def test_engine_syntax_is_only_text(
        self, patients: Engine[PatientSearchScope], text: str
    ) -> None:
        scope = patient_scope("tenant_a", "patient_1")
        assert patients.search(scope, SearchQuery(text), Leg.LEXICAL, 100).hits == ()

    def test_siblings_are_the_whole_family_inside_the_scope_only(
        self, patients: Engine[PatientSearchScope]
    ) -> None:
        parent = "tenant_a_patient_1_family"
        family = {i for i in patient_world() if i.chunk.parent_id == parent}
        assert len(family) == 3
        for owner in OWNERS:
            expected = family if owner == ("tenant_a", "patient_1") else set()
            assert set(patients.siblings(patient_scope(*owner), parent)) == expected
        early = patient_scope("tenant_a", "patient_1", NOW - TICK)
        assert list(patients.siblings(early, parent)) == []

    def test_every_h1_patient_gets_exactly_the_visible_chunks(
        self, h1: Engine[PatientSearchScope], h1_chunks: list[IndexedChunk]
    ) -> None:
        owners = set()
        for item in h1_chunks:
            assert isinstance(item.source, PatientSource)
            owners.add((item.source.tenant_id, item.source.patient_id))
        assert len(owners) == 12
        broad = SearchQuery("the signed form and note for the requested imaging service")
        for owner in owners:
            for as_of in (datetime(2026, 3, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC)):
                scope = patient_scope(*owner, as_of)
                hits = found(h1.search(scope, broad, Leg.DENSE, 100))
                assert hits == visible(h1_chunks, scope)
