"""Write and verify generated files without ever deleting unknown ones."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from careevidence.domain.errors import ValidationError


def _reject_unexpected_files(expected: Mapping[str, bytes], directory: Path) -> None:
    present = {p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file()}
    unexpected = sorted(present - expected.keys())
    if unexpected:
        raise ValidationError(f"Unexpected generated files: {', '.join(unexpected)}")


def write_files(rendered: Mapping[str, bytes], directory: Path) -> None:
    """Write every file. Files that do not belong to the set are reported, never deleted."""
    _reject_unexpected_files(rendered, directory)
    for path, content in rendered.items():
        target = directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def check_files(rendered: Mapping[str, bytes], directory: Path) -> None:
    """Raise when the files on disk differ from a fresh build."""
    _reject_unexpected_files(rendered, directory)
    drifted = [
        path
        for path, content in rendered.items()
        if not (directory / path).is_file() or (directory / path).read_bytes() != content
    ]
    if drifted:
        raise ValidationError(f"Files differ from a fresh build: {', '.join(drifted)}")
