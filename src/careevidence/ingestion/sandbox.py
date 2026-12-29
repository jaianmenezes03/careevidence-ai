"""Run a parser in a child process with limits on time, output and memory."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import IO

from careevidence.domain.errors import (
    ProcessingStoppedError,
    QuarantineError,
    QuarantineReason,
    UpstreamUnavailableError,
)
from careevidence.domain.validation import require
from careevidence.ingestion.process_tree import ProcessTree

# Only what a program needs to start. Credentials of the application stay out of the child.
_ENVIRONMENT = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR")
_READ_BYTES = 64 * 1024
_DRAIN_SECONDS = 1.0
_POLL_SECONDS = 0.1


@dataclass(frozen=True, slots=True)
class SandboxLimits:
    """Memory covers the address space on Linux and the committed memory on Windows."""

    timeout_seconds: float
    max_output_bytes: int
    max_memory_bytes: int | None = None

    def __post_init__(self) -> None:
        require(self.timeout_seconds > 0, "The time limit must be positive.")
        require(self.max_output_bytes > 0, "The output limit must be positive.")
        require(
            self.max_memory_bytes is None or self.max_memory_bytes > 0,
            "The memory limit must be positive.",
        )


class _OutputReader(threading.Thread):
    """Read the output of the child, and stop as soon as it is above the limit."""

    def __init__(self, pipe: IO[bytes], limit: int) -> None:
        super().__init__(daemon=True)
        self._pipe = pipe
        self._limit = limit
        self.output = bytearray()

    @property
    def exceeded(self) -> bool:
        return len(self.output) > self._limit

    def run(self) -> None:
        with self._pipe:
            while not self.exceeded:
                room = self._limit + 1 - len(self.output)
                chunk = os.read(self._pipe.fileno(), min(room, _READ_BYTES))
                if not chunk:
                    return
                self.output += chunk


def _feed(pipe: IO[bytes], content: bytes) -> None:
    # A child may stop before it reads everything. Its exit code tells the story.
    with suppress(OSError), pipe:
        pipe.write(content)


def _ends_in_time(
    tree: ProcessTree, reader: _OutputReader, deadline: float, stop: threading.Event | None
) -> bool:
    """Wait for the child to end by itself, unless it floods, runs late or has to stop."""
    while (left := deadline - time.monotonic()) > 0:
        if reader.exceeded or (stop is not None and stop.is_set()):
            return False
        wait = min(left, _POLL_SECONDS)
        if reader.is_alive():
            reader.join(wait)
        elif tree.wait_exit(wait):
            return not reader.exceeded
    return False


def run_sandboxed(
    command: Sequence[str],
    content: bytes,
    limits: SandboxLimits,
    ready: bytes = b"",
    stop: threading.Event | None = None,
) -> bytes:
    """Send the content to the command and return its output.

    A timeout, a crash or too much output raises ``QuarantineError``. The error output of the
    child is discarded, because it can quote the document. No process survives the call.

    A child that writes ``ready`` first says that it works and has not read the content yet.
    Whatever goes wrong before that is an ``UpstreamUnavailableError``, because it says nothing
    about the document. The mark is not part of the returned output.

    Setting ``stop`` from another thread ends the child with ``ProcessingStoppedError``.
    """
    deadline = time.monotonic() + limits.timeout_seconds
    environment = {name: os.environ[name] for name in _ENVIRONMENT if name in os.environ}
    try:
        tree = ProcessTree(command, environment, limits.max_memory_bytes)
    except OSError as exc:
        raise UpstreamUnavailableError("The document parser could not start.") from exc

    finished = False
    try:
        stdin, stdout = tree.process.stdin, tree.process.stdout
        assert stdin is not None and stdout is not None
        writer = threading.Thread(target=_feed, args=(stdin, content), daemon=True)
        reader = _OutputReader(stdout, limits.max_output_bytes)
        writer.start()
        reader.start()
        finished = _ends_in_time(tree, reader, deadline, stop)
    finally:
        exit_code = tree.kill()
    writer.join(_DRAIN_SECONDS)
    reader.join(_DRAIN_SECONDS)

    if not finished and stop is not None and stop.is_set():
        raise ProcessingStoppedError
    if not reader.output.startswith(ready):
        raise UpstreamUnavailableError("The document parser is not working.")
    if reader.exceeded:
        raise QuarantineError(QuarantineReason.PARSER_OUTPUT_LIMIT)
    if not finished:
        raise QuarantineError(QuarantineReason.PARSER_TIMEOUT)
    if exit_code != 0:
        raise QuarantineError(QuarantineReason.PARSER_CRASHED)
    return bytes(reader.output[len(ready) :])
