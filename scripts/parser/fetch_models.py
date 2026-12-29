"""Download the pinned models once. The parser container then reads them with no network.

A file that is already right is not downloaded again. A download gets its final name only after
its hash was checked, so an interrupted or changed one is never used.
"""

from __future__ import annotations

import shutil
import sys
import urllib.request
from pathlib import Path

from model_files import ModelFile, ModelFileError, load_pins, matches

MODELS = Path(__file__).resolve().parents[2] / ".local" / "parser-models"
TIMEOUT_SECONDS = 60


def fetch(directory: Path, pin: ModelFile) -> bool:
    """Bring one file and say whether it had to be downloaded."""
    if matches(directory, pin):
        return False
    target = directory / pin.path
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.partial")
    try:
        with (
            urllib.request.urlopen(pin.url, timeout=TIMEOUT_SECONDS) as response,
            partial.open("wb") as stream,
        ):
            shutil.copyfileobj(response, stream)
        if not matches(directory, ModelFile(f"{pin.path}.partial", pin.url, pin.sha256)):
            raise ModelFileError(f"The download of {pin.path} is not the pinned file.")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return True


def main() -> int:
    try:
        for pin in load_pins():
            print(f"{'downloaded' if fetch(MODELS, pin) else 'present'}: {pin.path}")
    except (ModelFileError, OSError) as error:
        print(f"Models are not ready: {error}", file=sys.stderr)
        return 1
    print(f"All model files match their pins in {MODELS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
