"""Look for content that must never reach the parser. Runs inside the sandbox.

Every object of the file is checked, also the ones no page uses, because another PDF reader
may find what this one ignores. Anything that does not follow the format is refused.
"""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Iterator
from math import isfinite

from pypdf import PdfReader, apply_configuration
from pypdf.errors import LimitReachedError
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    IndirectObject,
    StreamObject,
)

from careevidence.domain.errors import QuarantineError, QuarantineReason

MAX_PAGES = 200
MAX_PAGE_POINTS = 3400  # just above the long side of A0
MAX_DECODED_BYTES = 50_000_000
MAX_IMAGE_PIXELS = 50_000_000

_SCRIPT_KEYS = frozenset({"/JS", "/JavaScript", "/XFA"})
_FILE_KEYS = frozenset({"/EF", "/EmbeddedFiles", "/AF"})
# Tuples, because the values compared with them may be unhashable.
_SCRIPT_ACTIONS = ("/JavaScript", "/Rendition")
_EXTERNAL_ACTIONS = ("/Launch", "/SubmitForm", "/ImportData", "/GoToR", "/GoToE")
_EMBEDDED_TYPES = (
    "/EmbeddedFile",
    "/FileAttachment",
    "/RichMedia",
    "/3D",
    "/Movie",
    "/Sound",
    "/Screen",
)
_IMAGE_FILTERS = ("/DCTDecode", "/CCITTFaxDecode")
_DATA_FILTERS = (
    "/FlateDecode",
    "/LZWDecode",
    "/RunLengthDecode",
    "/ASCII85Decode",
    "/ASCIIHexDecode",
)


def inspect_pdf(content: bytes) -> int:
    """Return the number of pages, or raise ``QuarantineError``."""
    try:
        with apply_configuration(
            zlib_maximum_output_length=MAX_DECODED_BYTES,
            lzw_maximum_output_length=MAX_DECODED_BYTES,
            run_length_maximum_output_length=MAX_DECODED_BYTES,
            jbig2dec_binary=None,
        ):
            return _inspect(content)
    except QuarantineError:
        raise
    except (LimitReachedError, MemoryError):
        raise QuarantineError(QuarantineReason.DECODED_SIZE) from None
    except Exception:
        # The library raises many error types on broken files, and their messages quote them.
        raise QuarantineError(QuarantineReason.MALFORMED) from None


def _refuse_if(condition: bool, reason: QuarantineReason) -> None:
    if condition:
        raise QuarantineError(reason)


def _inspect(content: bytes) -> int:
    reader = PdfReader(io.BytesIO(content), strict=True)
    _refuse_if(reader.is_encrypted, QuarantineReason.ENCRYPTED)
    page_count = len(reader.pages)
    _refuse_if(page_count == 0, QuarantineReason.MALFORMED)
    _refuse_if(page_count > MAX_PAGES, QuarantineReason.TOO_MANY_PAGES)
    for page in reader.pages:
        unit = float(page.get("/UserUnit", 1))
        for side in (page.mediabox.width, page.mediabox.height):
            points = float(side) * unit
            fits = isfinite(points) and 0 < points <= MAX_PAGE_POINTS
            _refuse_if(not fits, QuarantineReason.PAGE_SIZE)

    decoded = 0
    for dictionary in _dictionaries(reader):
        _check_dictionary(dictionary)
        if isinstance(dictionary, StreamObject):
            _check_stream(dictionary)
            decoded += len(dictionary.get_data())
            _refuse_if(decoded > MAX_DECODED_BYTES, QuarantineReason.DECODED_SIZE)
    return page_count


def _dictionaries(reader: PdfReader) -> Iterator[DictionaryObject]:
    """Yield every dictionary of the file, nested ones included."""
    identifiers = [
        (number, generation) for generation, ids in reader.xref.items() for number in ids
    ]
    identifiers += [(number, 0) for number in reader.xref_objStm]
    yield from _nested(reader.trailer)
    for number, generation in identifiers:
        yield from _nested(reader.get_object(IndirectObject(number, generation, reader)))


def _nested(root: object) -> Iterator[DictionaryObject]:
    # References are not followed: each target is visited on its own.
    pending = [root]
    while pending:
        item = pending.pop()
        if isinstance(item, DictionaryObject):
            yield item
            pending += item.values()
        elif isinstance(item, ArrayObject):
            pending += item


def _resolved(dictionary: DictionaryObject, key: str) -> object:
    value = dictionary.get(key)
    return value.get_object() if isinstance(value, IndirectObject) else value


def _check_dictionary(dictionary: DictionaryObject) -> None:
    keys = dictionary.keys()
    action = _resolved(dictionary, "/S")
    _refuse_if(
        bool(keys & _SCRIPT_KEYS) or action in _SCRIPT_ACTIONS,
        QuarantineReason.SCRIPT,
    )
    _refuse_if(action in _EXTERNAL_ACTIONS, QuarantineReason.EXTERNAL_ACTION)
    kinds = (_resolved(dictionary, "/Type"), _resolved(dictionary, "/Subtype"))
    _refuse_if(
        bool(keys & _FILE_KEYS) or any(kind in _EMBEDDED_TYPES for kind in kinds),
        QuarantineReason.EMBEDDED_FILE,
    )


def _check_stream(stream: StreamObject) -> None:
    declared = _resolved(stream, "/Filter")
    filters = list(declared) if isinstance(declared, ArrayObject) else [declared]
    names = [f.get_object() if isinstance(f, IndirectObject) else f for f in filters]
    allowed = (*_IMAGE_FILTERS, *_DATA_FILTERS)
    # The image codecs are not run here, so they may only come last.
    _refuse_if(
        any(name is not None and name not in allowed for name in names)
        or any(name in _IMAGE_FILTERS for name in names[:-1])
        or _resolved(stream, "/F") is not None,
        QuarantineReason.UNSUPPORTED_FILTER,
    )
    if _resolved(stream, "/Subtype") == "/Image":
        width, height = (int(str(_resolved(stream, side))) for side in ("/Width", "/Height"))
        _refuse_if(
            width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS,
            QuarantineReason.DECODED_SIZE,
        )


def main() -> None:
    """Read a PDF from standard input and write the verdict as JSON."""
    result: dict[str, int | str]
    try:
        result = {"page_count": inspect_pdf(sys.stdin.buffer.read())}
    except QuarantineError as error:
        result = {"reason": error.reason.value}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
