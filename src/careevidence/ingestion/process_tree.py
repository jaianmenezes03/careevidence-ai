"""Start a process so that it and everything it starts can be stopped together."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence

_POLL_SECONDS = 0.01

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _CREATE_SUSPENDED = 0x4
    _PROCESS_ALL_ACCESS = 0x1FFFFF
    _EXTENDED_LIMIT_INFORMATION = 9
    _LIMIT_JOB_MEMORY = 0x200
    _LIMIT_KILL_ON_JOB_CLOSE = 0x2000

    class _BasicLimits(ctypes.Structure):
        _fields_ = (
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        )

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = (
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        )

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    _kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    )
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)

    def _check(succeeded: object) -> None:
        if not succeeded:
            raise ctypes.WinError(ctypes.get_last_error())

    class ProcessTree:
        """A process inside a job object, which also holds every descendant."""

        def __init__(
            self, command: Sequence[str], env: Mapping[str, str], max_memory_bytes: int | None
        ) -> None:
            self._job = _kernel32.CreateJobObjectW(None, None)
            _check(self._job)
            try:
                self._set_limits(max_memory_bytes)
                # Suspended, so that nothing runs before the process is inside the job.
                self.process = subprocess.Popen(  # noqa: S603
                    command,
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=_CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW,
                )
            except BaseException:
                _kernel32.CloseHandle(self._job)
                raise
            try:
                self._contain_and_resume()
            except BaseException:
                self.process.kill()
                self.kill()
                raise

        def _set_limits(self, max_memory_bytes: int | None) -> None:
            limits = _ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = _LIMIT_KILL_ON_JOB_CLOSE
            if max_memory_bytes is not None:
                limits.BasicLimitInformation.LimitFlags |= _LIMIT_JOB_MEMORY
                limits.JobMemoryLimit = max_memory_bytes
            _check(
                _kernel32.SetInformationJobObject(
                    self._job,
                    _EXTENDED_LIMIT_INFORMATION,
                    ctypes.byref(limits),
                    ctypes.sizeof(limits),
                )
            )

        def _contain_and_resume(self) -> None:
            handle = _kernel32.OpenProcess(_PROCESS_ALL_ACCESS, False, self.process.pid)
            _check(handle)
            try:
                _check(_kernel32.AssignProcessToJobObject(self._job, handle))
                _check(_ntdll.NtResumeProcess(handle) == 0)
            finally:
                _kernel32.CloseHandle(handle)

        def wait_exit(self, timeout: float) -> bool:
            """Return whether the process ended by itself in time."""
            try:
                self.process.wait(timeout)
            except subprocess.TimeoutExpired:
                return False
            return True

        def kill(self) -> int:
            """Stop whatever is left of the tree and return the exit code. Call it once."""
            _kernel32.TerminateJobObject(self._job, 1)
            _kernel32.CloseHandle(self._job)
            return self.process.wait()

else:
    import resource
    import signal

    class ProcessTree:
        """A process that leads its own process group."""

        def __init__(
            self, command: Sequence[str], env: Mapping[str, str], max_memory_bytes: int | None
        ) -> None:
            self.process = subprocess.Popen(  # noqa: S603
                command,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            if max_memory_bytes is not None:
                try:
                    resource.prlimit(
                        self.process.pid,
                        resource.RLIMIT_AS,
                        (max_memory_bytes, max_memory_bytes),
                    )
                except BaseException:
                    self.kill()
                    raise

        def wait_exit(self, timeout: float) -> bool:
            """Return whether the process ended by itself in time.

            The process is not reaped, so its ID cannot be reused before ``kill``.
            """
            deadline = time.monotonic() + timeout
            options = os.WEXITED | os.WNOHANG | os.WNOWAIT
            while os.waitid(os.P_PID, self.process.pid, options) is None:
                if time.monotonic() >= deadline:
                    return False
                time.sleep(_POLL_SECONDS)
            return True

        def kill(self) -> int:
            """Stop whatever is left of the tree and return the exit code. Call it once."""
            os.killpg(self.process.pid, signal.SIGKILL)
            return self.process.wait()
