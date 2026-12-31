"""How busy the PC was and how much memory a model took, read from Windows and the GPU driver.

Without these, a slow run cannot be told apart from a busy PC. Only Windows is read, because the
speed of ADR-031 is measured on the PC of ADR-029.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class CpuClock:
    """Seconds of all processors since the start: busy in total, and used by this process."""

    busy: float
    total: float
    own: float


@dataclass(slots=True)
class MachineLoad:
    """Shares of all processors during one measurement. They are set when it ends.

    ``others`` has the search engine too, because it runs outside this process.
    """

    own: float = 0.0
    others: float = 0.0


@contextmanager
def watch_load(read: Callable[[], CpuClock]) -> Iterator[MachineLoad]:
    """Compare two readings, so nothing runs beside the measurement."""
    load, before = MachineLoad(), read()
    yield load
    after = read()
    total = after.total - before.total
    if total > 0:
        load.own = (after.own - before.own) / total
        load.others = max(0.0, (after.busy - before.busy) / total - load.own)


def read_cpu() -> CpuClock:
    idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
    if not _library("kernel32").GetSystemTimes(*map(ctypes.byref, (idle, kernel, user))):
        raise OSError("Windows did not give the processor times.")
    total = kernel.value + user.value  # the kernel time includes the idle time
    return CpuClock((total - idle.value) / 1e7, total / 1e7, time.process_time())


class _MemoryCounters(ctypes.Structure):
    _fields_ = (
        ("size", ctypes.c_ulong),
        ("page_faults", ctypes.c_ulong),
        ("peak_working_set", ctypes.c_size_t),
        ("others", ctypes.c_size_t * 7),
    )


def peak_memory_mb() -> float:
    """Give the highest memory of this process since it started, so it never goes down."""
    counters = _MemoryCounters()
    counters.size = ctypes.sizeof(counters)
    read = _library("kernel32").K32GetProcessMemoryInfo
    read.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)
    this_process = ctypes.c_void_p(-1)
    if not read(this_process, ctypes.byref(counters), counters.size):
        raise OSError("Windows did not give the memory of the process.")
    return float(counters.peak_working_set) / 2**20


def gpu_memory_mb() -> float:
    """Give the memory in use on the GPU, by every program. PyTorch keeps what it once took."""
    answer = subprocess.run(
        [
            r"C:\Windows\System32\nvidia-smi.exe",
            "--query-gpu=memory.used",
            "--format=csv,noheader,nounits",
        ],
        capture_output=True,
        check=True,
        text=True,
        timeout=30,
    )
    return float(answer.stdout.split()[0])


def _library(name: str) -> Any:
    if os.name != "nt":
        raise OSError("The machine is read only on Windows.")
    return vars(ctypes)["WinDLL"](name)  # it exists only on Windows
