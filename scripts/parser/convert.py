"""Runs inside the parser container: a PDF on standard input, our JSON contract on standard output.

It only reports what Docling found. Rules about headers, units and doubt live in
``careevidence.adapters.parsing``. The library is imported late, so that the conversion can be
tested on a computer without it.
"""

from __future__ import annotations

import io
import json
import os
import sys
from collections.abc import Iterable
from importlib.metadata import version
from pathlib import Path
from typing import Any

CONTRACT_VERSION = 1
READY = b"ready\n"  # everything after it is about the document
MODELS = "/models"
# A picture has no text of its own.
_WITHOUT_TEXT = frozenset({"picture", "chart"})


def _place(item: Any) -> dict[str, Any]:
    """Page, box and origin. An item in several places has no single citation, so it fails."""
    (place,) = item.prov
    return {
        "page": place.page_no,
        "box": list(place.bbox.as_tuple()),
        "origin": place.bbox.coord_origin.value,
    }


def _cell(cell: Any) -> dict[str, Any]:
    return {
        "row": cell.start_row_offset_idx,
        "column": cell.start_col_offset_idx,
        "text": cell.text,
        "header": cell.column_header,
        "box": list(cell.bbox.as_tuple()) if cell.bbox else None,
        "origin": cell.bbox.coord_origin.value if cell.bbox else None,
    }


def to_output(pages: Iterable[Any], items: Iterable[Any], parser_version: str) -> dict[str, Any]:
    """Build the contract from Docling pages and from its items in reading order."""
    found = []
    for item in items:
        label = item.label.value
        if label in _WITHOUT_TEXT:
            continue
        # The host refuses labels it does not know, so nothing is dropped here in silence.
        record = {"label": label, "text": getattr(item, "text", ""), **_place(item)}
        if label == "table":
            record["cells"] = [_cell(cell) for cell in item.data.table_cells]
        found.append(record)
    return {
        "contract": CONTRACT_VERSION,
        "parser_version": parser_version,
        "pages": [
            {"number": page.page_no, "width": page.size.width, "height": page.size.height}
            for page in pages
        ],
        "items": found,
    }


def _load() -> Any:
    """Build the converter and load its models, so that a broken one fails before the document."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(
        artifacts_path=MODELS,
        do_ocr=True,
        do_table_structure=True,
        ocr_options=RapidOcrOptions(),
    )
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )
    converter.initialize_pipeline(InputFormat.PDF)
    return converter


def _convert(converter: Any, content: bytes) -> dict[str, Any]:
    from docling.datamodel.base_models import DocumentStream
    from docling_core.types.doc import ContentLayer

    result = converter.convert(DocumentStream(name="input.pdf", stream=io.BytesIO(content)))
    if result.status.value != "success":
        raise RuntimeError("The conversion is not complete.")
    document = result.document
    # Page headers and footers are left out unless they are asked for.
    layers = {ContentLayer.BODY, ContentLayer.FURNITURE}
    items = [item for item, _ in document.iterate_items(included_content_layers=layers)]
    name = f"docling-{version('docling')}+rapidocr-{version('rapidocr')}"
    return to_output(document.pages.values(), items, name)


def main() -> None:
    from model_files import check_models, load_pins

    # Libraries may print to standard output, so it is moved to standard error for them.
    answer = os.dup(1)
    os.dup2(2, 1)
    check_models(Path(MODELS), load_pins())
    converter = _load()
    with os.fdopen(answer, "wb") as stream:
        stream.write(READY)
        stream.flush()
        stream.write(json.dumps(_convert(converter, sys.stdin.buffer.read())).encode())


if __name__ == "__main__":
    main()
