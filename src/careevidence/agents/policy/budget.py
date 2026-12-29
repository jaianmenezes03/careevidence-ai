"""The budget of one run, shared by parallel calls."""

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock

from careevidence.domain.validation import require


@dataclass(frozen=True, slots=True)
class CallLimits:
    """The most that one call of a tool may return or take."""

    records: int
    bytes: int
    seconds: float

    def __post_init__(self) -> None:
        require(min(self.records, self.bytes, self.seconds) > 0, "Call limits must be positive.")


@dataclass(frozen=True, slots=True)
class Usage:
    calls: int = 0
    records: int = 0
    bytes: int = 0
    seconds: float = 0.0


class Budget:
    """Reserves the worst case of a call before it runs and returns what it did not use."""

    def __init__(self, limits: Usage) -> None:
        self._left = limits
        self._lock = Lock()

    @property
    def left(self) -> Usage:
        with self._lock:
            return self._left

    def reserve(self, call: CallLimits) -> bool:
        """Take one call and its limits, or nothing at all."""
        with self._lock:
            left = self._left
            after = Usage(
                left.calls - 1,
                left.records - call.records,
                left.bytes - call.bytes,
                left.seconds - call.seconds,
            )
            if min(after.calls, after.records, after.bytes, after.seconds) < 0:
                return False
            self._left = after
            return True

    def settle(self, call: CallLimits, *, records: int, bytes_: int, seconds: float) -> None:
        """Charge the real cost. The call itself is never returned, and time may go below zero."""
        with self._lock:
            left = self._left
            self._left = Usage(
                left.calls,
                left.records + call.records - records,
                left.bytes + call.bytes - bytes_,
                left.seconds + call.seconds - seconds,
            )
