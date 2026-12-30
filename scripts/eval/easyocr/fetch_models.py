"""Put the parser models and the pinned EasyOCR models in one folder for the comparison image."""

from __future__ import annotations

import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "parser"))

from fetch_models import MODELS, fetch  # noqa: E402
from model_files import load_pins  # noqa: E402

TARGET = ROOT / ".local" / "parser-models-easyocr"


def main() -> None:
    shutil.rmtree(TARGET, ignore_errors=True)
    shutil.copytree(MODELS, TARGET, copy_function=os.link)
    for pin in load_pins(Path(__file__).with_name("models.json")):
        fetch(TARGET, pin)
        archive = TARGET / pin.path
        with zipfile.ZipFile(archive) as content:
            (member,) = content.namelist()
            (archive.parent / Path(member).name).write_bytes(content.read(member))
        archive.unlink()
        print(f"ready: {Path(member).name}")


if __name__ == "__main__":
    main()
