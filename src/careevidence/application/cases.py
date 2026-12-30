"""Case and run application use cases with strict tenant/patient scoping."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime

from careevidence.domain.entities import ActorContext, CaseRun, Role, RunStatus, SyntheticCase
from careevidence.domain.errors import (
    AuthorizationError,
    IdempotencyConflictError,
    NotFoundError,
    ValidationError,
)
from careevidence.domain.ports import CaseRepository, ClockPort, RunRepository


@dataclass(frozen=True, slots=True)
class CreateRunInput:
    """Validated input for creating a version-pinned documentation run."""

    case_id: str
    policy_id: str
    as_of: datetime
    configuration_id: str
    idempotency_key: str


def compute_request_fingerprint(data: CreateRunInput) -> str:
    """Deterministic SHA-256 fingerprint binding an Idempotency-Key to request parameters."""
    canonical = json.dumps(
        {
            "case_id": data.case_id,
            "policy_id": data.policy_id,
            "as_of": data.as_of.isoformat(),
            "configuration_id": data.configuration_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ListCasesUseCase:
    """Returns only synthetic cases authorized for the caller's tenant and patient scope."""

    def __init__(self, case_repo: CaseRepository) -> None:
        self._case_repo = case_repo

    def execute(self, actor: ActorContext) -> list[SyntheticCase]:
        cases = self._case_repo.list_by_tenant(actor.tenant_id)
        return [c for c in cases if actor.can_access_patient(c.tenant_id, c.patient_id)]


class GetCaseUseCase:
    """Fetches a single case, returning consistent 404 on cross-tenant/unauthorized access."""

    def __init__(self, case_repo: CaseRepository) -> None:
        self._case_repo = case_repo

    def execute(self, actor: ActorContext, case_id: str) -> SyntheticCase:
        case = self._case_repo.get_by_id(tenant_id=actor.tenant_id, case_id=case_id)
        if case is None or not actor.can_access_patient(case.tenant_id, case.patient_id):
            raise NotFoundError("Case not found.")
        return case


class GetRunUseCase:
    """Fetches a run with its case. A run of a hidden case is like a run that does not exist."""

    def __init__(self, case_repo: CaseRepository, run_repo: RunRepository) -> None:
        self._case_repo = case_repo
        self._run_repo = run_repo

    def execute(self, actor: ActorContext, run_id: str) -> tuple[CaseRun, SyntheticCase]:
        run = self._run_repo.get_by_id(tenant_id=actor.tenant_id, run_id=run_id)
        if run is not None:
            case = self._case_repo.get_by_id(tenant_id=run.tenant_id, case_id=run.case_id)
            if case is not None and actor.can_access_patient(case.tenant_id, case.patient_id):
                return run, case
        raise NotFoundError("Run not found.")


class CreateRunUseCase:
    """Creates a queued, version-pinned case run with idempotency protection."""

    def __init__(
        self,
        case_repo: CaseRepository,
        run_repo: RunRepository,
        clock: ClockPort,
    ) -> None:
        self._case_repo = case_repo
        self._run_repo = run_repo
        self._clock = clock

    def execute(self, actor: ActorContext, data: CreateRunInput) -> CaseRun:
        if Role.REVIEWER not in actor.roles and Role.ADMIN not in actor.roles:
            raise AuthorizationError("Caller role cannot create case runs.")

        if not data.idempotency_key.strip():
            raise ValidationError("Idempotency-Key header is required.")

        case = self._case_repo.get_by_id(tenant_id=actor.tenant_id, case_id=data.case_id)
        if case is None or not actor.can_access_patient(case.tenant_id, case.patient_id):
            raise NotFoundError("Case not found.")

        fingerprint = compute_request_fingerprint(data)
        existing = self._run_repo.get_by_idempotency_key(
            tenant_id=actor.tenant_id,
            actor_id=actor.actor_id,
            case_id=data.case_id,
            idempotency_key=data.idempotency_key,
        )
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise IdempotencyConflictError()
            return existing

        run_id_seed = f"{actor.tenant_id}:{data.case_id}:{data.idempotency_key}:{fingerprint}"
        run_id = f"run_syn_{hashlib.sha256(run_id_seed.encode('utf-8')).hexdigest()[:12]}"
        run = CaseRun(
            run_id=run_id,
            case_id=case.case_id,
            tenant_id=actor.tenant_id,
            actor_id=actor.actor_id,
            policy_id=data.policy_id,
            as_of=data.as_of,
            configuration_id=data.configuration_id,
            status=RunStatus.QUEUED,
            idempotency_key=data.idempotency_key,
            request_fingerprint=fingerprint,
            created_at=self._clock.now_utc(),
        )
        self._run_repo.save(run)
        return run
