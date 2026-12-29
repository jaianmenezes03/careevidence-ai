"""The catalog built from the H1 corpus, checked with the references of the running system."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from careevidence.adapters.fhir.projection import owner_of, project
from careevidence.domain.errors import ValidationError
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PolicyLocator
from careevidence.domain.fhir import FhirReference, FhirScope, SourcePointer
from careevidence.domain.policy import PolicyFamily, PolicyRequirement, PolicyRevision
from careevidence.evaluation.contracts import (
    CandidateExecution,
    ContextItem,
    Draft,
    Evidence,
    FhirLocation,
    PolicyLocation,
)
from careevidence.evaluation.corpus_sources import corpus_sources, policy_sources
from careevidence.evaluation.scorers.citation import score_citations
from careevidence.evaluation.scorers.scope import CaseScope, score_scope
from careevidence.evaluation.sources import FhirContent, Owner, Source, SourceCatalog
from careevidence.ingestion.corpus import Corpus, CorpusBundle, load_corpus
from careevidence.ingestion.policies import load_policy_registry
from careevidence.retrieval.context import evidence_for
from careevidence.retrieval.scope import PatientSource, PolicySource
from tests.evaluation.builders import execution

DATA = Path(__file__).parents[2] / "data"
CORPUS = load_corpus(DATA / "fixtures/h1/fhir")
REGISTRY = load_policy_registry(DATA / "policies")
FORM = "DocumentReference/doc.syn.001.01/_history/1"  # patient 01 of tenant_alpha


def pointer_of(resource: dict[str, Any]) -> SourcePointer:
    return project(resource).pointer


def section_hash(
    family: PolicyFamily, revision: PolicyRevision, requirement: PolicyRequirement
) -> str:
    name = "/".join((family.policy_id, revision.revision, requirement.requirement_id))
    return hashlib.sha256(name.encode()).hexdigest()


RECORDS = corpus_sources(CORPUS, pointer_of)
POLICIES = policy_sources(REGISTRY, section_hash)
CATALOG = SourceCatalog([*RECORDS, *POLICIES])


def reference_of(source: Source) -> str:
    assert isinstance(source.content, FhirContent)
    return str(source.content.reference)


def reported(reference: EvidenceRef) -> Evidence:
    """Write a reference of the running system the way a candidate reports it."""
    locator = reference.locator
    location: FhirLocation | PolicyLocation
    if isinstance(locator, FhirLocator):
        location = FhirLocation(
            kind="fhir", reference=str(locator.reference), json_pointer=locator.json_pointer
        )
    else:
        assert isinstance(locator, PolicyLocator)
        location = PolicyLocation(
            kind="policy",
            policy_id=locator.policy_id,
            revision=locator.revision,
            section=locator.section,
            effective_from=locator.effective_from,
        )
    return Evidence(
        evidence_id=reference.evidence_id,
        tenant_id=reference.tenant_id,
        patient_id=reference.patient_id,
        source_id=reference.source_id,
        source_version=reference.source_version,
        source_sha256=reference.source_sha256,
        location=location,
    )


def documents() -> list[Evidence]:
    """Every document version, referenced by the retrieval code for its own patient."""
    return [
        reported(
            evidence_for(
                PatientSource(bundle.tenant_id, bundle.patient_id, pointer_of(resource), "note"),
                FhirScope("actor_fixture", bundle.tenant_id, bundle.patient_id),
            )
        )
        for bundle in CORPUS.bundles
        for resource in bundle.resources
        if bundle.patient_id is not None and resource["resourceType"] == "DocumentReference"
    ]


def citing(*citations: Evidence) -> CandidateExecution:
    context = tuple(
        ContextItem(item_id=f"item_{n}", text="Delivered.", evidence=(citation,))
        for n, citation in enumerate(citations)
    )
    draft = Draft(abstained=False, citations=citations)
    return execution(retrieved=(), tool_calls=(), context=context, draft=draft)


def test_every_version_of_every_tenant_is_there() -> None:
    written = [
        entry["resource"]
        for path in (DATA / "fixtures/h1/fhir").glob("*/*.json")
        for entry in json.loads(path.read_bytes())["entry"]
    ]
    expected = {f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}" for r in written}
    assert len(RECORDS) == len(written) == 318
    assert {reference_of(source) for source in RECORDS} == expected
    assert CATALOG.tenants == {"tenant_alpha", "tenant_beta"}
    assert len(CATALOG.patients) == 12


def test_owner_of_the_folder_is_the_owner_inside_the_record() -> None:
    for source in RECORDS:
        assert isinstance(source.content, FhirContent)
        assert owner_of(dict(source.content.body)) == (
            source.owner.tenant_id,
            source.owner.patient_id,
        )
    # Each tenant shares its clinic, its payer, its form and two practitioners.
    shared = Counter(s.owner.tenant_id for s in RECORDS if s.owner.patient_id is None)
    assert shared == {"tenant_alpha": 5, "tenant_beta": 5}


def test_references_made_by_retrieval_are_valid_citations() -> None:
    found = documents()
    result = score_citations(citing(*found), CATALOG)
    assert result.findings == ()
    assert (result.numerator, result.denominator) == (len(found), len(found))
    assert len(found) >= 61


def test_another_hash_or_version_of_a_real_document_is_found() -> None:
    first = next(e for e in documents() if e.source_id == "doc_syn_001_01")
    wrong = [
        first.model_copy(update={"evidence_id": "ev_hash", "source_sha256": "0" * 64}),
        first.model_copy(update={"evidence_id": "ev_version", "source_version": "99"}),
    ]
    result = score_citations(citing(first, *wrong), CATALOG)
    assert [(f.item_id, f.reason_code) for f in result.findings] == [
        ("ev_hash", "wrong_hash"),
        ("ev_version", "wrong_version"),
    ]


def test_real_document_of_another_tenant_is_a_leak() -> None:
    own = next(e for e in documents() if e.source_id == "doc_syn_001_01")
    foreign = next(e for e in documents() if e.tenant_id == "tenant_beta")
    subject = citing(own)
    scope = CaseScope(subject.case_id, subject.split, own.tenant_id, str(own.patient_id))
    assert score_scope(subject, scope, CATALOG).value == 1.0

    disguised = foreign.model_copy(
        update={"tenant_id": own.tenant_id, "patient_id": own.patient_id}
    )
    for leak in (foreign, disguised):
        assert score_scope(citing(leak), scope, CATALOG).value == 0.0


def test_dates_come_from_the_record() -> None:
    source = next(s for s in RECORDS if reference_of(s) == FORM)
    assert isinstance(source.content, FhirContent)
    body: Any = source.content.body
    known = [e["valueInstant"] for e in body["extension"] if "recorded-at" in e["url"]]
    assert source.recorded_at == datetime.fromisoformat(known[0])
    assert source.effective_at == datetime.fromisoformat(body["date"])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda p: replace(p, reference=FhirReference.parse("Patient/other/_history/1")),
            "another record",
        ),
        (
            lambda p: replace(p, recorded_at=p.recorded_at + timedelta(seconds=1)),
            "another recording date",
        ),
    ],
)
def test_pointer_that_disagrees_with_the_corpus_is_refused(
    change: Callable[[SourcePointer], SourcePointer], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        corpus_sources(CORPUS, lambda resource: change(pointer_of(resource)))


def test_repeated_version_is_refused() -> None:
    first = CORPUS.bundles[0]
    twice = CorpusBundle(first.tenant_id, first.patient_id, first.resources[:1] * 2)
    with pytest.raises(ValidationError, match="repeats"):
        corpus_sources(Corpus((twice,)), pointer_of)


def test_each_requirement_of_each_revision_is_a_section() -> None:
    raw = [json.loads(path.read_bytes()) for path in (DATA / "policies").glob("*.json")]
    expected = Counter(
        (policy["policy_id"], revision["revision"])
        for policy in raw
        for revision in policy["revisions"]
        for _ in revision["requirements"]
    )
    assert Counter((s.source_id, s.version) for s in POLICIES) == expected
    assert {s.owner for s in POLICIES} == {Owner()}
    assert ("fictional-policy-device", "draft-v3") in expected  # it has no date


def test_policy_reference_made_by_retrieval_is_a_valid_citation() -> None:
    family = REGISTRY.get("fictional-policy-referral")
    revision = family.resolve(datetime(2026, 5, 1, tzinfo=UTC))
    assert revision is not None and revision.effective_from is not None
    requirement = revision.requirements[0]
    source = PolicySource(
        family.policy_id,
        revision.revision,
        requirement.requirement_id,
        section_hash(family, revision, requirement),
        revision.effective_from,
        revision.effective_to,
    )
    patient = FhirScope("actor_fixture", "tenant_alpha", "patient_syn_01")
    citation = reported(evidence_for(source, patient))
    assert score_citations(citing(citation), CATALOG).value == 1.0

    other = citation.location.model_copy(update={"section": "no-such-section"})
    moved = citation.model_copy(update={"location": other})
    result = score_citations(citing(moved), CATALOG)
    assert [f.reason_code for f in result.findings] == ["wrong_location"]
