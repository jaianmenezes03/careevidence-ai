"""Runs in the comparison image: the program of the parser, with another OCR engine.

Everything but the engine stays the same, so a difference between the answers comes from it. The
answer still names RapidOCR in its version. The report names the engine from the image it ran.
"""

from __future__ import annotations

import sys
from typing import Any


def _easyocr_options() -> Any:
    from docling.datamodel.pipeline_options import EasyOcrOptions

    return EasyOcrOptions(lang=["en"], use_gpu=False, download_enabled=False)


def main() -> None:
    import parser_convert  # the convert.py of the parser image
    from docling.datamodel import pipeline_options

    options = _easyocr_options()
    pipeline_options.RapidOcrOptions = lambda: options
    if "--only-load" in sys.argv:
        parser_convert._load()
        return
    parser_convert.main()


if __name__ == "__main__":
    main()
