"""Deterministic in-memory adapters for the H0 test profile."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

from careevidence.domain.entities import CaseRun, SyntheticCase


class SystemClock:
    """UTC wall-clock adapter."""

    def now_utc(self) -> datetime:
        return datetime.now(tz=UTC)


class StaticHealthProbe:
    """Deterministic readiness probe for local/test execution."""

    def __init__(self, *, name: str, ready: bool = True) -> None:
        self._name = name
        self._ready = ready

    @property
    def name(self) -> str:
        return self._name

    def is_ready(self) -> bool:
        return self._ready


class InMemoryCaseRepository:
    """Tenant-partitioned in-memory case store."""

    def __init__(self, initial_cases: Iterable[SyntheticCase] = ()) -> None:
        self._cases: dict[tuple[str, str], SyntheticCase] = {
            (c.tenant_id, c.case_id): c for c in initial_cases
        }

    def list_by_tenant(self, tenant_id: str) -> list[SyntheticCase]:
        return [c for (t_id, _), c in self._cases.items() if t_id == tenant_id]

    def get_by_id(self, *, tenant_id: str, case_id: str) -> SyntheticCase | None:
        return self._cases.get((tenant_id, case_id))


class InMemoryRunRepository:
    """Tenant-partitioned in-memory run store with idempotency index."""

    def __init__(self) -> None:
        self._runs: dict[tuple[str, str], CaseRun] = {}
        self._by_idempotency: dict[tuple[str, str, str, str], CaseRun] = {}

    def get_by_idempotency_key(
        self,
        *,
        tenant_id: str,
        actor_id: str,
        case_id: str,
        idempotency_key: str,
    ) -> CaseRun | None:
        return self._by_idempotency.get((tenant_id, actor_id, case_id, idempotency_key))

    def save(self, run: CaseRun) -> None:
        self._runs[(run.tenant_id, run.run_id)] = run
        self._by_idempotency[(run.tenant_id, run.actor_id, run.case_id, run.idempotency_key)] = run

    def list_by_cases(self, *, tenant_id: str, case_ids: frozenset[str]) -> list[CaseRun]:
        runs = [
            run
            for (owner, _), run in self._runs.items()
            if owner == tenant_id and run.case_id in case_ids
        ]
        return sorted(runs, key=lambda run: run.created_at)

    def get_by_id(self, *, tenant_id: str, run_id: str) -> CaseRun | None:
        return self._runs.get((tenant_id, run_id))
