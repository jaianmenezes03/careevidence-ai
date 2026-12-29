"""The pinned model files. Shared by the download on the host and the parser in the container."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

PINS = Path(__file__).with_name("models.json")


class ModelFileError(RuntimeError):
    """A model file is missing or is not the pinned one."""


@dataclass(frozen=True, slots=True)
class ModelFile:
    path: str
    url: str
    sha256: str


def load_pins(source: Path = PINS) -> tuple[ModelFile, ...]:
    return tuple(ModelFile(**entry) for entry in json.loads(source.read_text(encoding="utf-8")))


def matches(directory: Path, pin: ModelFile) -> bool:
    """Whether the file holds the pinned content. A missing file does not."""
    try:
        with (directory / pin.path).open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == pin.sha256
    except FileNotFoundError:
        return False


def check_models(directory: Path, pins: tuple[ModelFile, ...]) -> None:
    """Refuse to go on when any pinned file is missing or changed."""
    wrong = [pin.path for pin in pins if not matches(directory, pin)]
    if wrong:
        raise ModelFileError(f"Missing or changed model files: {', '.join(wrong)}")
