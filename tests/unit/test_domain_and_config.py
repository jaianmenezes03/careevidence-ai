"""Unit and property-based tests for domain invariants and Settings security rules."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError as PydanticValidationError

from careevidence.adapters.config import Environment, ExecutionProfile, Settings
from careevidence.domain.entities import (
    ActorContext,
    EvidenceRequirement,
    RequirementStatus,
    ReviewDecision,
    Role,
    RunStatus,
)
from careevidence.workers.skeleton import build_worker_heartbeat


@pytest.mark.unit
def test_settings_rejects_dev_identity_in_public_or_full_profile() -> None:
    with pytest.raises(PydanticValidationError, match="forbidden"):
        Settings(env=Environment.PUBLIC, enable_dev_identity=True)

    with pytest.raises(PydanticValidationError, match="forbidden"):
        Settings(env=Environment.STAGING, enable_dev_identity=True)

    with pytest.raises(PydanticValidationError, match="forbidden"):
        Settings(profile=ExecutionProfile.DEMO_FULL, enable_dev_identity=True)

    safe_public = Settings(
        env=Environment.PUBLIC,
        profile=ExecutionProfile.DEMO_FULL,
        enable_dev_identity=False,
    )
    assert safe_public.enable_dev_identity is False


@pytest.mark.unit
@given(
    actor_tenant=st.text(min_size=1, max_size=24),
    case_tenant=st.text(min_size=1, max_size=24),
    patient_id=st.text(min_size=1, max_size=24),
)
def test_property_cross_tenant_access_always_denied(
    actor_tenant: str,
    case_tenant: str,
    patient_id: str,
) -> None:
    actor = ActorContext(
        actor_id="actor_1",
        tenant_id=actor_tenant,
        roles=frozenset({Role.ADMIN, Role.REVIEWER}),
        assigned_patient_ids=frozenset({patient_id}),
    )
    assert actor.can_access_patient(case_tenant, patient_id) is (actor_tenant == case_tenant)
    unassigned = replace(actor, assigned_patient_ids=frozenset())
    assert unassigned.can_access_patient(case_tenant, patient_id) is False


@pytest.mark.unit
def test_enums_and_worker_heartbeat() -> None:
    assert ReviewDecision.ACCEPT_DRAFT.value == "ACCEPT_DRAFT"
    assert RunStatus.AWAITING_REVIEW.value == "AWAITING_REVIEW"
    req = EvidenceRequirement(
        requirement_id="signed-referral",
        status=RequirementStatus.PRESENT,
        summary="Signed synthetic referral present.",
        evidence_ids=("ev_syn_001",),
    )
    assert req.evidence_ids == ("ev_syn_001",)

    hb = build_worker_heartbeat(Settings())
    assert hb.status == "idle_ready"
    assert hb.profile == "test"
