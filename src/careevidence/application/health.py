"""Liveness and readiness use cases."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from careevidence.domain.ports import HealthCheckPort


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    """Aggregated readiness state for the API service."""

    status: str
    profile: str
    checks: dict[str, bool]

    @property
    def is_ready(self) -> bool:
        return all(self.checks.values())


class CheckHealthUseCase:
    """Evaluates all registered readiness probes."""

    def __init__(self, *, profile: str, probes: Sequence[HealthCheckPort]) -> None:
        self._profile = profile
        self._probes = tuple(probes)

    def execute(self) -> ReadinessReport:
        checks = {probe.name: probe.is_ready() for probe in self._probes}
        status = "ready" if all(checks.values()) else "degraded"
        return ReadinessReport(status=status, profile=self._profile, checks=checks)
