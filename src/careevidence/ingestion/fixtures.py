"""Deterministic H0 synthetic fixture generator (zero real PHI, reproducible checksums)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from careevidence.domain.entities import SyntheticCase

_FIXED_CREATED_AT = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class FixtureBundle:
    """Deterministic bundle of synthetic H0 tenants and cases with content checksum."""

    seed: int
    cases: tuple[SyntheticCase, ...]
    sha256: str


def generate_h0_fixture(*, seed: int = 202601) -> FixtureBundle:
    """Generate deterministic two-tenant synthetic cases for H0 testing and verification."""
    specs = (
        ("tenant_alpha", "patient_syn_a1", "sr_syn_101", "fictional-policy-referral"),
        ("tenant_alpha", "patient_syn_a2", "sr_syn_102", "fictional-policy-imaging"),
        ("tenant_beta", "patient_syn_b1", "sr_syn_201", "fictional-policy-referral"),
        ("tenant_beta", "patient_syn_b2", "sr_syn_202", "fictional-policy-device"),
    )

    cases: list[SyntheticCase] = []
    for idx, (tenant_id, patient_id, sr_ref, policy_family) in enumerate(specs, start=1):
        id_material = f"{seed}:{tenant_id}:{patient_id}:{sr_ref}"
        short_hash = hashlib.sha256(id_material.encode("utf-8")).hexdigest()[:8]
        cases.append(
            SyntheticCase(
                case_id=f"case_syn_{idx:02d}_{short_hash}",
                tenant_id=tenant_id,
                patient_id=patient_id,
                service_request_ref=sr_ref,
                policy_family=policy_family,
                created_at=_FIXED_CREATED_AT,
            )
        )

    serialized = json.dumps(
        [
            {
                "case_id": c.case_id,
                "tenant_id": c.tenant_id,
                "patient_id": c.patient_id,
                "service_request_ref": c.service_request_ref,
                "policy_family": c.policy_family,
                "created_at": c.created_at.isoformat(),
            }
            for c in cases
        ],
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return FixtureBundle(seed=seed, cases=tuple(cases), sha256=digest)
