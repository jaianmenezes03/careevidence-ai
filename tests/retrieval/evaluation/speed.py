"""Step 1 of ADR-031: time the retrieval path under load, and take a depth by speed alone.

No quality number is read here. A request is timed from the moment a worker starts it, so the
time it waits for a busy model counts.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from math import ceil
from time import perf_counter

from careevidence.domain.validation import require
from tests.retrieval.evaluation.selection import MAX_DEGRADED_SHARE, MAX_P95_MS

DEPTHS = (50, 20, 10)
REQUESTS, REPETITIONS, CONCURRENCY = 200, 3, 5


@dataclass(frozen=True, slots=True)
class Repetition:
    """Times of every request of one repetition, in milliseconds."""

    latencies_ms: tuple[float, ...]
    degraded: int

    def percentile(self, share: float) -> float:
        """Give the smallest time that at least this share of the requests did not pass."""
        ordered = sorted(self.latencies_ms)
        return ordered[ceil(share * len(ordered)) - 1]

    @property
    def is_fast_enough(self) -> bool:
        """Degraded requests are counted too, because the time limit can hide a slow model."""
        share = self.degraded / len(self.latencies_ms)
        return self.percentile(0.95) <= MAX_P95_MS and share <= MAX_DEGRADED_SHARE


@dataclass(frozen=True, slots=True)
class DepthRun:
    """Every repetition of one depth of one model on one device."""

    depth: int
    repetitions: tuple[Repetition, ...]

    def __post_init__(self) -> None:
        require(self.depth in DEPTHS, "The depth is not one of ADR-031.")
        require(len(self.repetitions) >= REPETITIONS, "The depth has too few repetitions.")
        require(
            all(len(item.latencies_ms) >= REQUESTS for item in self.repetitions),
            "A repetition has too few requests.",
        )

    @property
    def p95_ms(self) -> float:
        """Give the worst repetition, because every one must pass."""
        return max(item.percentile(0.95) for item in self.repetitions)

    @property
    def is_fast_enough(self) -> bool:
        return all(item.is_fast_enough for item in self.repetitions)


def time_depth(
    depth: int, ask: Callable[[int], bool], *, clock: Callable[[], float] = perf_counter
) -> DepthRun:
    """Send every request with the workers of ADR-031.

    ``ask`` runs the request of that number and says if it was degraded. A failure stops the
    measurement, so a failed request never looks fast.
    """

    def timed(number: int) -> tuple[float, bool]:
        started = clock()
        degraded = ask(number)
        return (clock() - started) * 1000, degraded

    repetitions = []
    with ThreadPoolExecutor(CONCURRENCY) as workers:
        for _ in range(CONCURRENCY):  # the first calls of a model are slower
            ask(0)
        for _ in range(REPETITIONS):
            found = list(workers.map(timed, range(REQUESTS)))
            repetitions.append(
                Repetition(tuple(ms for ms, _ in found), sum(degraded for _, degraded in found))
            )
    return DepthRun(depth, tuple(repetitions))


def largest_depth(runs: Iterable[DepthRun]) -> int | None:
    """Take the largest depth that is fast enough. Without one, the model cannot be chosen."""
    by_depth = {run.depth: run for run in runs}
    require(by_depth.keys() == set(DEPTHS), "Every depth of ADR-031 must be measured.")
    return next((depth for depth in DEPTHS if by_depth[depth].is_fast_enough), None)
