"""Turn a rendered document into an image-only PDF that looks scanned.

Needs the ``docgen`` dependency group. The same seed always gives the same pixels.
"""

from __future__ import annotations

import io
import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

import pypdfium2
from PIL import Image, ImageChops, ImageFilter

from careevidence.domain.documents import NormalizedBox
from careevidence.ingestion.raw_pdf import build_pdf, stream
from careevidence.ingestion.render import move_boxes
from careevidence.ingestion.render_truth import PageTruth

_DPI = 150
_SCANNER_BED = 70


@dataclass(frozen=True, slots=True)
class ScanProfile:
    """Damage applied to a page. Angle is counterclockwise, in degrees."""

    angle: float
    noise: int
    blur: float
    ink: int
    quality: int


CLEAN_SCAN = ScanProfile(angle=0.6, noise=12, blur=0.4, ink=30, quality=60)
POOR_SCAN = ScanProfile(angle=-2.4, noise=48, blur=1.1, ink=110, quality=35)


def _damage(image: Image.Image, profile: ScanProfile, seed: int) -> Image.Image:
    # Lift black towards gray, as faded ink does.
    faded = image.point([profile.ink + (255 - profile.ink) * v // 255 for v in range(256)])
    turned = faded.rotate(profile.angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
    blurred = turned.filter(ImageFilter.GaussianBlur(profile.blur))
    pixels = random.Random(seed).randbytes(image.width * image.height)  # noqa: S311
    span = 2 * profile.noise + 1
    noise = Image.frombytes("L", image.size, pixels).point([v % span for v in range(256)])
    return ImageChops.add(blurred, noise, scale=1, offset=-profile.noise)


def _turn(angle: float, width: float, height: float, box: NormalizedBox) -> NormalizedBox:
    """Smallest upright box around a box turned with the page around its center."""
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    corners = [
        ((x - 0.5) * width, (y - 0.5) * height) for x in (box.x0, box.x1) for y in (box.y0, box.y1)
    ]
    xs = [(dx * cos + dy * sin) / width + 0.5 for dx, dy in corners]
    ys = [(dy * cos - dx * sin) / height + 0.5 for dx, dy in corners]
    return NormalizedBox(min(xs), min(ys), max(xs), max(ys))


def scan_pdf(
    content: bytes,
    truth: PageTruth,
    profile: ScanProfile,
    seed: int,
    cut: Callable[[PageTruth], float] = lambda _: 0.0,
) -> tuple[bytes, PageTruth]:
    """Rasterize every page, damage it, and move the truth boxes with the page.

    ``cut`` receives the moved boxes and says which part of the first page, from its top, is lost.
    """
    moved: PageTruth | None = None
    pages: list[tuple[int, int, bytes]] = []
    document = pypdfium2.PdfDocument(content)
    try:
        for index in range(len(document)):
            image = document[index].render(scale=_DPI / 72, grayscale=True).to_pil().convert("L")
            buffer = io.BytesIO()
            damaged = _damage(image, profile, seed * 1000 + index)
            if moved is None:
                moved = move_boxes(truth, partial(_turn, profile.angle, image.width, image.height))
                lost = round(cut(moved) * image.height)
                damaged.paste(_SCANNER_BED, (0, 0, image.width, lost))
            damaged.save(buffer, "JPEG", quality=profile.quality)
            pages.append((image.width, image.height, buffer.getvalue()))
    finally:
        document.close()

    kids = b" ".join(b"%d 0 R" % (3 + 3 * index) for index in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages)),
    ]
    for index, (width, height, jpeg) in enumerate(pages):
        number = 3 + 3 * index
        size = b"%.2f %.2f" % (width * 72 / _DPI, height * 72 / _DPI)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %s] /Contents %d 0 R"
            b" /Resources << /XObject << /Im %d 0 R >> >> >>" % (size, number + 1, number + 2)
        )
        scale = size.replace(b" ", b" 0 0 ")
        objects.append(stream(b"q %s 0 0 cm /Im Do Q" % scale))
        objects.append(
            stream(
                jpeg,
                b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray"
                b" /BitsPerComponent 8 /Filter /DCTDecode" % (width, height),
            )
        )
    assert moved is not None
    return build_pdf(objects), moved
