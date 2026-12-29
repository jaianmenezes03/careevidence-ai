"""Draw a cited box on the image of its page, to check a citation by eye.

Needs the ``docgen`` dependency group. The PDF is opened only in a child process (ADR-025).
"""

from __future__ import annotations

import io
import json
import sys

from careevidence.domain.evidence import PageLocator
from careevidence.ingestion.sandbox import SandboxLimits, run_sandboxed

_COMMAND = (sys.executable, "-I", "-m", "careevidence.evidence.page_image")
_LIMITS = SandboxLimits(
    timeout_seconds=60, max_output_bytes=50 * 1024 * 1024, max_memory_bytes=2 * 1024 * 1024 * 1024
)
_DPI = 150
_COLOR = (220, 0, 0)
_MARGIN = 3  # pixels between the box and the line, so the line never covers the text


def draw_citation(content: bytes, locator: PageLocator) -> bytes:
    """Return the cited page as a PNG with the box outlined."""
    arguments = json.dumps([locator.page, locator.box.as_tuple()])
    return run_sandboxed((*_COMMAND, arguments), content, _LIMITS)


def _render(content: bytes, page: int, box: tuple[float, float, float, float]) -> bytes:
    import pypdfium2
    from PIL import ImageDraw

    document = pypdfium2.PdfDocument(content)
    try:
        image = document[page - 1].render(scale=_DPI / 72).to_pil().convert("RGB")
    finally:
        document.close()
    x0, y0, x1, y1 = box
    outline = (
        x0 * image.width - _MARGIN,
        y0 * image.height - _MARGIN,
        x1 * image.width + _MARGIN,
        y1 * image.height + _MARGIN,
    )
    ImageDraw.Draw(image).rectangle(outline, outline=_COLOR, width=2)
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


def main() -> None:
    """Read a PDF from standard input and write the PNG to standard output."""
    page, box = json.loads(sys.argv[1])
    sys.stdout.buffer.write(_render(sys.stdin.buffer.read(), page, box))


if __name__ == "__main__":
    main()
