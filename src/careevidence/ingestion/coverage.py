"""How much of the text of a document the parser found (ADR-004)."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

from careevidence.domain.documents import ParsedDocument

_WORD = re.compile(r"\w+")


def text_coverage(declared: Sequence[str], parsed: ParsedDocument) -> float:
    """Return the smaller of two shares, from 0 to 1.

    The first is the share of the words declared by the PDF that the parser found on the same
    page. The second is the share of pages with any parsed text. A scan declares no words, so
    only the second one can be measured there: it finds lost pages, not lost lines.
    """
    found: dict[int, Counter[str]] = {page: Counter() for page in range(1, len(declared) + 1)}
    for block in parsed.blocks:
        for text in [cell.text for cell in block.cells] or [block.text]:
            found.setdefault(block.page, Counter()).update(_words(text))
    expected = {page: Counter(_words(text)) for page, text in enumerate(declared, start=1)}
    total = sum(words.total() for words in expected.values())
    matched = sum((words & found[page]).total() for page, words in expected.items())
    pages = sum(1 for page in expected if found[page]) / len(expected) if expected else 0.0
    return min(matched / total, pages) if total else pages


def _words(text: str) -> list[str]:
    return _WORD.findall(unicodedata.normalize("NFKC", text).casefold())
