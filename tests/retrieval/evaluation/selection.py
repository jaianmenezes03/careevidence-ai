"""The selection rule of ADR-031, steps 1 to 4, written before any quality result exists.

It chooses on ``selection`` and proves nothing. Step 5 needs ``confirmation``, which stays closed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from careevidence.domain.validation import require
from tests.retrieval.evaluation.quality import PRIMARY, RECALL, PairedReport

# Absolute, in nDCG@10. The owner set it on 2026-12-30.
MINIMUM_GAIN = 0.05
MAX_P95_MS = 1_000.0
MAX_DEGRADED_SHARE = 0.01
# Means that differ only by rounding are equal.
_ROUNDING = 1e-9


class Refusal(StrEnum):
    """Why a model cannot be chosen, in the order of the checks."""

    NOT_MEASURED = "speed_and_cost_not_measured"
    TOO_SLOW = "too_slow"
    UNSAFE = "unsafe"
    DEGRADED = "too_many_degraded_requests"
    GAIN_TOO_SMALL = "gain_too_small"
    RECALL_LOSS = "recall_loss"


@dataclass(frozen=True, slots=True)
class Operation:
    """Speed and cost of the retrieval path, at the depth that step 1 took by speed alone."""

    depth: int
    p95_ms: float
    on_cpu: bool
    compute_ms_per_request: float
    peak_memory_mib: float


@dataclass(frozen=True, slots=True)
class Challenger:
    """A model with its quality and its cost. Without the second it cannot be chosen."""

    quality: PairedReport
    operation: Operation | None


@dataclass(frozen=True, slots=True)
class Choice:
    """The model that goes to ``confirmation``, or none, and why each other one stayed out."""

    model: str | None
    refused: Mapping[str, Refusal]


def choose(challengers: Iterable[Challenger]) -> Choice:
    """Take the cheapest model among the ones that count as equal to the best."""
    challengers = tuple(challengers)
    names = [item.quality.challenger for item in challengers]
    require(len(set(names)) == len(names), "A model is offered twice.")
    require(
        len({item.quality.baseline for item in challengers}) <= 1,
        "All models are compared with the same baseline.",
    )
    refused: dict[str, Refusal] = {}
    kept: list[tuple[PairedReport, Operation]] = []
    for item in challengers:
        reason = _refusal(item)
        if reason is not None:
            refused[item.quality.challenger] = reason
        elif item.operation is not None:
            kept.append((item.quality, item.operation))
    if not kept:
        return Choice(None, refused)
    best = max(quality.gain(PRIMARY) for quality, _ in kept)
    equal = [pair for pair in kept if best - pair[0].gain(PRIMARY) < MINIMUM_GAIN - _ROUNDING]
    chosen, _ = min(equal, key=lambda pair: (not pair[1].on_cpu, pair[1].p95_ms))
    return Choice(chosen.challenger, refused)


def _refusal(item: Challenger) -> Refusal | None:
    quality, operation = item.quality, item.operation
    if operation is None:
        return Refusal.NOT_MEASURED
    if operation.p95_ms > MAX_P95_MS:
        return Refusal.TOO_SLOW
    if quality.unsafe:
        return Refusal.UNSAFE
    if quality.degraded_share > MAX_DEGRADED_SHARE:
        return Refusal.DEGRADED
    if quality.gain(PRIMARY) < MINIMUM_GAIN - _ROUNDING:
        return Refusal.GAIN_TOO_SMALL
    if quality.gain(RECALL) < -_ROUNDING:
        return Refusal.RECALL_LOSS
    return None
