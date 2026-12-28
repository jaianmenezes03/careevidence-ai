"""FHIR identity, reference, scope, policy interval and oracle invariants."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.domain.dataset import ExpectedRequirement, GoldEvidence
from careevidence.domain.entities import ActorContext, RequirementStatus, Role
from careevidence.domain.errors import NotFoundError, ValidationError
from careevidence.domain.fhir import (
    FhirReference,
    FhirScope,
    ResourceType,
    SourcePointer,
    from_fhir_id,
    to_fhir_id,
)
from careevidence.domain.policy import (
    EvidenceKind,
    PolicyFamily,
    PolicyRequirement,
    PolicyRevision,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
DOMAIN_IDS = st.from_regex(r"[A-Za-z][A-Za-z0-9_-]{0,63}", fullmatch=True)


@pytest.mark.unit
@given(domain_id=DOMAIN_IDS)
def test_id_mapping_is_reversible_and_fhir_safe(domain_id: str) -> None:
    fhir_id = to_fhir_id(domain_id)
    assert re.fullmatch(r"[A-Za-z0-9.-]{1,64}", fhir_id)
    assert from_fhir_id(fhir_id) == domain_id


@pytest.mark.unit
@pytest.mark.parametrize("bad", ["", "a" * 65, "1abc", "a.b", "a/b", "a b", "pação", "abc\n"])
def test_invalid_domain_ids_rejected(bad: str) -> None:
    with pytest.raises(ValidationError):
        to_fhir_id(bad)


@pytest.mark.unit
def test_reference_parses_current_and_versioned_forms() -> None:
    current = FhirReference.parse("Patient/patient.syn.a1")
    assert current == FhirReference(ResourceType.PATIENT, "patient.syn.a1")
    versioned = FhirReference.parse("DocumentReference/doc.1/_history/2")
    assert versioned.version == "2"
    assert str(versioned) == "DocumentReference/doc.1/_history/2"
    assert versioned.unversioned() == FhirReference(ResourceType.DOCUMENT_REFERENCE, "doc.1")


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad",
    [
        "",
        "Patient",
        "Patient/",
        "Claim/x",
        "patient/x",
        "#contained",
        "https://example.org/fhir/Patient/x",
        "Patient/x?_include=*",
        "Patient/../x",
        "Patient/..",
        "Patient/x/_history/",
        "Patient/x/_history/1/extra",
        "Patient/x\n",
        "urn:uuid:00000000-0000-0000-0000-000000000000",
    ],
)
def test_unsafe_or_unsupported_references_rejected(bad: str) -> None:
    with pytest.raises(ValidationError):
        FhirReference.parse(bad)


def _actor(*patients: str, role: Role = Role.REVIEWER) -> ActorContext:
    return ActorContext("actor_1", "tenant_alpha", frozenset({role}), frozenset(patients))


@pytest.mark.security
@pytest.mark.parametrize("role", [Role.REVIEWER, Role.ADMIN, Role.PUBLIC_DEMO])
def test_empty_assignment_never_grants_fhir_scope(role: Role) -> None:
    with pytest.raises(NotFoundError):
        FhirScope.for_actor(_actor(role=role), "patient_syn_a1")


@pytest.mark.security
def test_scope_requires_assigned_patient_and_reading_role() -> None:
    scope = FhirScope.for_actor(_actor("patient_syn_a1"), "patient_syn_a1")
    assert (scope.tenant_id, scope.patient_id) == ("tenant_alpha", "patient_syn_a1")
    assert scope.owns("tenant_alpha", "patient_syn_a1")
    assert not scope.owns("tenant_beta", "patient_syn_a1")
    assert not scope.owns("tenant_alpha", "patient_syn_a2")
    with pytest.raises(NotFoundError):
        FhirScope.for_actor(_actor("patient_syn_a1"), "patient_syn_a2")
    with pytest.raises(NotFoundError):
        FhirScope.for_actor(_actor("patient_syn_a1", role=Role.EVAL_ENGINEER), "patient_syn_a1")


@pytest.mark.unit
def test_source_pointer_requires_version_hash_and_aware_time() -> None:
    reference = FhirReference(ResourceType.PATIENT, "p", "1")
    pointer = SourcePointer(reference, "synthetic-ehr", "a" * 64, T0)
    assert pointer.effective_at is None
    with pytest.raises(ValidationError):
        SourcePointer(reference.unversioned(), "synthetic-ehr", "a" * 64, T0)
    with pytest.raises(ValidationError):
        SourcePointer(reference, "synthetic-ehr", "nope", T0)
    with pytest.raises(ValidationError):
        SourcePointer(reference, "synthetic-ehr", "a" * 64, T0.replace(tzinfo=None))


REQUIREMENT = PolicyRequirement("signed-referral", "Signed referral", EvidenceKind.REFERRAL)


def _revision(name: str, start: datetime | None, end: datetime | None) -> PolicyRevision:
    return PolicyRevision(name, start, end, (REQUIREMENT,))


@pytest.mark.unit
def test_policy_interval_is_half_open_and_gaps_resolve_to_none() -> None:
    change, gap_end = T0 + timedelta(days=30), T0 + timedelta(days=40)
    family = PolicyFamily(
        "fictional-policy-x",
        "X",
        (_revision("v1", T0, change), _revision("v2", gap_end, None)),
    )
    tick = timedelta(microseconds=1)
    assert family.resolve(T0 - tick) is None
    assert family.resolve(T0) is family.revisions[0]
    assert family.resolve(change - tick) is family.revisions[0]
    assert family.resolve(change) is None
    assert family.resolve(gap_end) is family.revisions[1]
    with pytest.raises(ValidationError):
        family.resolve(T0.replace(tzinfo=None))


@pytest.mark.unit
def test_unknown_effective_date_never_resolves() -> None:
    family = PolicyFamily("f", "F", (_revision("v1", T0, None), _revision("draft", None, None)))
    assert family.resolve(T0) is family.revisions[0]
    assert family.undated_revisions == (family.revisions[1],)


@pytest.mark.unit
def test_invalid_policy_definitions_rejected() -> None:
    with pytest.raises(ValidationError, match="overlap"):
        PolicyFamily(
            "f",
            "F",
            (_revision("v1", T0, None), _revision("v2", T0 + timedelta(days=1), None)),
        )
    with pytest.raises(ValidationError, match="revision"):
        PolicyFamily("f", "F", (_revision("v1", T0, None), _revision("v1", None, None)))
    with pytest.raises(ValidationError):
        _revision("v1", T0, T0)
    with pytest.raises(ValidationError):
        _revision("v1", None, T0)
    with pytest.raises(ValidationError):
        PolicyRevision("v1", T0, None, ())
    with pytest.raises(ValidationError):
        PolicyRevision("v1", T0, None, (REQUIREMENT, REQUIREMENT))


def _gold(evidence_id: str, resource_id: str) -> GoldEvidence:
    reference = FhirReference(ResourceType.DOCUMENT_REFERENCE, resource_id, "1")
    return GoldEvidence(evidence_id, reference, "$.status")


@pytest.mark.unit
def test_oracle_label_invariants() -> None:
    one, other = _gold("ev_1", "doc.1"), _gold("ev_2", "doc.2")
    ExpectedRequirement("r", RequirementStatus.PRESENT, (one,))
    ExpectedRequirement("r", RequirementStatus.MISSING)
    ExpectedRequirement("r", RequirementStatus.CONTRADICTORY, (one, other))
    invalid: list[tuple[RequirementStatus, tuple[GoldEvidence, ...]]] = [
        (RequirementStatus.PRESENT, ()),
        (RequirementStatus.PRESENT, (one, one)),
        (RequirementStatus.MISSING, (one,)),
        (RequirementStatus.CONTRADICTORY, (one,)),
        (RequirementStatus.CONTRADICTORY, (one, _gold("ev_3", "doc.1"))),
    ]
    for status, evidence in invalid:
        with pytest.raises(ValidationError):
            ExpectedRequirement("r", status, evidence)
    with pytest.raises(ValidationError):
        GoldEvidence("ev_1", one.reference.unversioned(), "$.status")
    with pytest.raises(ValidationError):
        GoldEvidence("ev_1", one.reference, "status")
