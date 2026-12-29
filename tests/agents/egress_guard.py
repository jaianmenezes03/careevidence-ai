"""Record and stop every attempt of this process to leave the machine.

It uses an audit hook of Python, which cannot be removed and also sees an attempt whose error the
caller hides, as tracing clients do. It does not see connections opened by C code, such as libpq,
gRPC or uvloop, so what runs under it must not use them.
"""

from __future__ import annotations

import contextlib
import os
import socket
import sys
from pathlib import Path
from typing import Any
from weakref import WeakSet

LOOPBACK = ("127.0.0.1", "::1")
CONNECTIONS = {"socket.connect", "socket.sendto", "socket.sendmsg"}
OTHER_WAYS_OUT = {
    "socket.getaddrinfo",
    "socket.gethostbyname",
    "socket.gethostbyaddr",
    "socket.getnameinfo",
    # Another process would not have this hook.
    "subprocess.Popen",
    "os.system",
    "os.exec",
    "os.posix_spawn",
    "os.spawn",
    "os.startfile",
}


class EgressError(RuntimeError):
    """The process tried to leave the machine."""


def install(log: Path) -> None:
    """Write one line to ``log`` for each attempt, until the process ends."""
    descriptor = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    ours: WeakSet[socket.socket] = WeakSet()

    def hook(event: str, arguments: tuple[Any, ...]) -> None:
        if event == "socket.bind":
            ours.add(arguments[0])
        elif event in OTHER_WAYS_OUT or (event in CONNECTIONS and not _is_ours(arguments[1], ours)):
            os.write(descriptor, f"{event}\n".encode())
            raise EgressError(event)

    sys.addaudithook(hook)


def _is_ours(address: object, ours: WeakSet[socket.socket]) -> bool:
    """Whether a socket of this process listens there. On Windows an event loop calls itself.

    Any other local port is refused, because a trace collector usually listens on this machine.
    """
    if not isinstance(address, tuple) or address[0] not in LOOPBACK:
        return False
    for bound in list(ours):
        with contextlib.suppress(OSError):  # it is already closed
            if bound.getsockname()[:2] == address[:2]:
                return True
    return False
