"""Run the parser image with no network and stop it whatever happens (ADR-025)."""

from __future__ import annotations

import math
import re
import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from careevidence.domain.errors import CareEvidenceError
from careevidence.domain.validation import require
from careevidence.ingestion.sandbox import SandboxLimits, run_sandboxed
from careevidence.telemetry.logging import get_logger

DEFAULT_LIMITS = SandboxLimits(timeout_seconds=300, max_output_bytes=20 * 1024 * 1024)
_REMOVE_LIMITS = SandboxLimits(timeout_seconds=30, max_output_bytes=64 * 1024)
_IMAGE = re.compile(r"(?:[a-z0-9][a-z0-9._/:-]*@)?sha256:[0-9a-f]{64}")
_MODELS = "/models"
_MEMORY = "4g"
_READY = b"ready\n"  # written by scripts/parser/convert.py


@dataclass(frozen=True, slots=True)
class ParserContainer:
    """One container for each document. The image is named by its hash, never by a tag.

    Docker down, no image or a wrong model is ``UpstreamUnavailableError``. Only a problem after
    the parser is loaded counts against the document. Setting ``stop`` removes the container and
    raises ``ProcessingStoppedError``.
    """

    image: str
    models: Path
    limits: SandboxLimits = DEFAULT_LIMITS
    docker: Sequence[str] = ("docker",)
    stop: threading.Event | None = None

    def __post_init__(self) -> None:
        require(_IMAGE.fullmatch(self.image) is not None, "The parser image needs a hash.")
        require("," not in str(self.models), "The model path cannot contain a comma.")

    def run(self, content: bytes) -> bytes:
        name = f"careevidence-parser-{uuid.uuid4().hex}"
        finished = False
        try:
            output = run_sandboxed(self._command(name), content, self.limits, _READY, self.stop)
            finished = True
        finally:
            # Stopping the Docker client leaves its container running.
            if not finished:
                self._remove(name)
        return output

    def _command(self, name: str) -> list[str]:
        # The container also stops by itself, in case this process dies before removing it.
        seconds = str(math.ceil(self.limits.timeout_seconds))
        return [
            *self.docker,
            "run",
            "--rm",
            "--interactive",
            f"--name={name}",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--tmpfs=/tmp",
            f"--mount=type=bind,source={self.models.resolve()},target={_MODELS},readonly",
            f"--memory={_MEMORY}",
            f"--memory-swap={_MEMORY}",
            "--cpus=4",
            "--pids-limit=256",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65534:65534",
            "--log-driver=none",
            "--entrypoint=timeout",
            self.image,
            "--signal=KILL",
            seconds,
            "python",
            "/app/convert.py",
        ]

    def _remove(self, name: str) -> None:
        try:
            run_sandboxed([*self.docker, "rm", "--force", name], b"", _REMOVE_LIMITS)
        except CareEvidenceError as error:
            # The first error explains more, and the container has its own time limit.
            get_logger("careevidence.parsing").warning(
                "parser_container_not_removed", container=name, reason=error.code
            )
