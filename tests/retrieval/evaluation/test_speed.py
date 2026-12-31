"""Timing under load and the choice of a depth, with times written by hand."""

from __future__ import annotations

from collections.abc import Sequence
from threading import Barrier, Lock

import pytest

from careevidence.domain.errors import ValidationError
from tests.retrieval.evaluation.speed import (
    CONCURRENCY,
    DEPTHS,
    REPETITIONS,
    REQUESTS,
    DepthRun,
    Repetition,
    largest_depth,
    time_depth,
)

FAST = Repetition((100.0,) * 200, 0)


def slow(count: int, ms: float = 1_001.0) -> Repetition:
    return Repetition((100.0,) * (200 - count) + (ms,) * count, 0)


def depth_run(depth: int, *repetitions: Repetition) -> DepthRun:
    return DepthRun(depth, (*repetitions, *(FAST,) * (3 - len(repetitions))))


def test_the_percentile_is_the_time_of_a_real_request() -> None:
    times = Repetition(tuple(float(ms) for ms in range(200, 0, -1)), 0)
    assert (times.percentile(0.5), times.percentile(0.95), times.percentile(1)) == (100, 190, 200)


@pytest.mark.parametrize(
    ("repetition", "passes"),
    [
        (slow(10), True),
        (slow(11), False),
        (slow(200, ms=1_000.0), True),
        (Repetition(FAST.latencies_ms, 2), True),
        (Repetition(FAST.latencies_ms, 3), False),
    ],
)
def test_one_bad_repetition_refuses_the_depth(repetition: Repetition, passes: bool) -> None:
    run = depth_run(50, FAST, repetition)
    assert run.is_fast_enough is passes
    assert run.p95_ms == repetition.percentile(0.95)


@pytest.mark.parametrize(
    ("too_slow", "expected"),
    [((), 50), ((50,), 20), ((50, 20), 10), ((50, 20, 10), None), ((20,), 50)],
)
def test_the_largest_fast_depth_is_taken(too_slow: Sequence[int], expected: int | None) -> None:
    runs = [depth_run(d, slow(200) if d in too_slow else FAST) for d in reversed(DEPTHS)]
    assert largest_depth(runs) == expected


def test_an_incomplete_measurement_is_refused() -> None:
    with pytest.raises(ValidationError, match="Every depth"):
        largest_depth([depth_run(50), depth_run(20)])
    with pytest.raises(ValidationError, match="not one of"):
        depth_run(30)
    with pytest.raises(ValidationError, match="few repetitions"):
        DepthRun(50, (FAST, FAST))
    with pytest.raises(ValidationError, match="few requests"):
        depth_run(50, Repetition((100.0,) * 199, 0))


def test_requests_run_together_and_the_first_ones_are_not_timed() -> None:
    together, lock = Barrier(CONCURRENCY), Lock()
    asked: list[int] = []

    def ask(number: int) -> bool:
        with lock:
            asked.append(number)
            is_warm = len(asked) > CONCURRENCY
        if is_warm:
            together.wait(timeout=10)  # it breaks unless this many requests are open at once
        return is_warm and number == 7

    run = time_depth(20, ask)
    assert len(asked) == CONCURRENCY + REPETITIONS * REQUESTS
    assert [len(item.latencies_ms) for item in run.repetitions] == [REQUESTS] * REPETITIONS
    assert [item.degraded for item in run.repetitions] == [1] * REPETITIONS


def test_a_failed_request_stops_the_measurement() -> None:
    def ask(number: int) -> bool:
        if number == 150:
            raise RuntimeError("engine down")
        return False

    with pytest.raises(RuntimeError, match="engine down"):
        time_depth(20, ask)
