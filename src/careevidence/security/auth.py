"""Authorization identity helpers.

NOTE: Dev identity headers are strictly limited to local/test profiles and rejected at
startup in demo-full/public profiles per Section 11.1 of the architecture specification.
"""

from __future__ import annotations

from collections.abc import Mapping

from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import AuthorizationError


def parse_dev_identity_headers(
    headers: Mapping[str, str],
    *,
    dev_identity_enabled: bool,
) -> ActorContext:
    """Parse test-only identity headers into an ActorContext."""
    if not dev_identity_enabled:
        raise AuthorizationError("Authentication required (dev identity is disabled).")

    normalized = {k.lower(): v.strip() for k, v in headers.items()}
    actor_id = normalized.get("x-dev-actor-id", "")
    tenant_id = normalized.get("x-dev-tenant-id", "")
    raw_roles = normalized.get("x-dev-roles", "")
    raw_patients = normalized.get("x-dev-patients", "")

    if not actor_id or not tenant_id or not raw_roles:
        raise AuthorizationError("Missing authentication context.")

    roles: set[Role] = set()
    for token in raw_roles.split(","):
        cleaned = token.strip()
        if not cleaned:
            continue
        try:
            roles.add(Role(cleaned))
        except ValueError as exc:
            raise AuthorizationError("Invalid role in authentication context.") from exc

    if not roles:
        raise AuthorizationError("At least one valid role is required.")

    assigned_patients = frozenset(p.strip() for p in raw_patients.split(",") if p.strip())
    return ActorContext(
        actor_id=actor_id,
        tenant_id=tenant_id,
        roles=frozenset(roles),
        assigned_patient_ids=assigned_patients,
    )
