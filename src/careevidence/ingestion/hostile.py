"""Small synthetic files that intake must refuse, one reason each."""

from __future__ import annotations

import io
import zipfile
import zlib

from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen.canvas import Canvas

from careevidence.ingestion.raw_pdf import build_pdf, stream

MANY_PAGES = 400
_BOMB_BYTES = 64 * 1024 * 1024
_PAGE = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 420 595] >>"


def _one_page(catalog: bytes = b"", *extra: bytes, page: bytes = _PAGE) -> bytes:
    """One empty page plus additions. Extra objects are numbered from 4."""
    return build_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R %s >>" % catalog,
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            page,
            *extra,
        ]
    )


def _many_pages() -> bytes:
    kids = b" ".join(b"%d 0 R" % number for number in range(3, 3 + MANY_PAGES))
    return build_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, MANY_PAGES),
            *[_PAGE] * MANY_PAGES,
        ]
    )


def _encrypted() -> bytes:
    buffer = io.BytesIO()
    encryption = StandardEncryption("synthetic", ownerPassword="synthetic-owner", strength=128)
    canvas = Canvas(buffer, pagesize=(420, 595), invariant=1, encrypt=encryption)
    canvas.drawString(36, 500, "Synthetic encrypted document")
    canvas.save()
    return buffer.getvalue()


def _archive() -> bytes:
    buffer = io.BytesIO()
    entry = zipfile.ZipInfo("note.txt", (2026, 1, 1, 0, 0, 0))
    entry.create_system = 3  # otherwise it records the system that built the file
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(entry, "synthetic")
    return buffer.getvalue()


def build_hostile_samples() -> dict[str, bytes]:
    """Return every sample by file name."""
    bomb = zlib.compress(bytes(_BOMB_BYTES), 9)
    bomb_page = _PAGE.replace(b">>", b"/Contents 4 0 R >>")
    script = b"(app.alert\\('synthetic'\\))"
    return {
        "active_script.pdf": _one_page(b"/OpenAction << /S /JavaScript /JS %s >>" % script),
        "archive.pdf": _archive(),
        "attachment.pdf": _one_page(
            b"/Names << /EmbeddedFiles << /Names [(note.txt) 4 0 R] >> >>",
            b"<< /Type /Filespec /F (note.txt) /EF << /F 5 0 R >> >>",
            stream(b"synthetic", b"/Type /EmbeddedFile"),
        ),
        "compression_bomb.pdf": _one_page(
            b"", stream(bomb, b"/Filter /FlateDecode"), page=bomb_page
        ),
        "encrypted.pdf": _encrypted(),
        "huge_page.pdf": _one_page(page=_PAGE.replace(b"420 595", b"2000000 2000000")),
        "launch_action.pdf": _one_page(b"/OpenAction << /S /Launch /F (synthetic.exe) >>"),
        "many_pages.pdf": _many_pages(),
        "truncated.pdf": _one_page()[:180],
        "web_page.pdf": b"<!DOCTYPE html><html><body>synthetic</body></html>\n",
    }
