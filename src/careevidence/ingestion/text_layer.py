"""Read the text a PDF declares, to compare it with what the parser found. Runs in the sandbox."""

from __future__ import annotations

import io
import json
import sys

from pypdf import PdfReader, apply_configuration

from careevidence.ingestion.pdf_inspection import MAX_DECODED_BYTES


def read_text_layer(content: bytes) -> list[str]:
    """Return the text of each page. A scanned page has none."""
    with apply_configuration(
        zlib_maximum_output_length=MAX_DECODED_BYTES,
        lzw_maximum_output_length=MAX_DECODED_BYTES,
        run_length_maximum_output_length=MAX_DECODED_BYTES,
        jbig2dec_binary=None,
    ):
        return [page.extract_text() for page in PdfReader(io.BytesIO(content)).pages]


if __name__ == "__main__":
    sys.stdout.write(json.dumps(read_text_layer(sys.stdin.buffer.read())))
