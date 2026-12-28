"""What each rendered document really says and where, kept apart from the documents."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import count
from string import Template

from careevidence.domain.documents import NormalizedBox
from careevidence.domain.errors import ValidationError

type Style = Mapping[str, str]

_DOCUMENT_TEMPLATES = (
    "referral_form",
    "order_form",
    "visit_note",
    "letter",
    "notice",
    "injection",
)


@dataclass(frozen=True, slots=True)
class TextField:
    """A value inside the document text, by character range."""

    name: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class PlacedBox:
    page: int
    box: NormalizedBox


@dataclass(frozen=True, slots=True)
class FieldTruth:
    """A field may wrap, so it can cover more than one box."""

    name: str
    text: str
    boxes: tuple[PlacedBox, ...]


@dataclass(frozen=True, slots=True)
class CellTruth:
    row: int
    column: int
    text: str
    is_header: bool
    place: PlacedBox


@dataclass(frozen=True, slots=True)
class PageTruth:
    fields: tuple[FieldTruth, ...]
    cells: tuple[CellTruth, ...]
    page_count: int


def _pattern(template: str) -> re.Pattern[str]:
    """Turn a template into a pattern where a repeated name must repeat its value."""
    parts: list[str] = []
    seen: set[str] = set()
    position = 0
    for match in Template.pattern.finditer(template):
        name = match["named"] or match["braced"]
        if name is None:
            raise ValidationError("Document templates only use named values.")
        parts.append(re.escape(template[position : match.start()]))
        parts.append(f"(?P={name})" if name in seen else f"(?P<{name}>.+?)")
        seen.add(name)
        position = match.end()
    parts.append(re.escape(template[position:]))
    return re.compile("".join(parts))


def locate_fields(text: str, style: Style) -> tuple[TextField, ...]:
    """Find the template that produced a text and the exact range of every value in it."""
    found: list[re.Match[str]] = []
    for name in _DOCUMENT_TEMPLATES:
        if name not in style:
            continue
        template = style[name]
        signatures = ("signed", "unsigned") if "$signature" in template else ("unsigned",)
        for signature in signatures:
            filled = template.replace("$signature", style[signature])
            match = _pattern(filled).fullmatch(text)
            if match is not None:
                found.append(match)
    if len(found) != 1:
        raise ValidationError(f"Document text matches {len(found)} templates instead of one.")
    match = found[0]
    return tuple(
        TextField(name, *match.span(name)) for name in sorted(match.groupdict(), key=match.start)
    )


def _box(place: PlacedBox) -> dict[str, object]:
    return {"page": place.page, "box": [round(value, 5) for value in place.box.as_tuple()]}


def render_truth_line(path: str, truth: PageTruth, details: Mapping[str, object]) -> str:
    """Serialize the truth of one file as one JSON line."""
    return json.dumps(
        {
            "path": path,
            **details,
            "pages": truth.page_count,
            "fields": [
                {"name": f.name, "text": f.text, "boxes": [_box(b) for b in f.boxes]}
                for f in truth.fields
            ],
            "cells": [
                {
                    "row": c.row,
                    "column": c.column,
                    "text": c.text,
                    "header": c.is_header,
                    **_box(c.place),
                }
                for c in truth.cells
            ],
        },
        ensure_ascii=False,
    )


def wrap_ranges(text: str, fits: int) -> list[tuple[int, int]]:
    """Split text into lines of at most ``fits`` characters, keeping character ranges."""
    if fits < 1:
        raise ValidationError("A line needs room for at least one character.")
    lines: list[tuple[int, int]] = []
    start = 0
    for line in text.split("\n"):
        end = start + len(line)
        position = start
        for _ in count():
            if end - position <= fits:
                lines.append((position, end))
                break
            cut = text.rfind(" ", position + 1, position + fits + 1)
            if cut == -1:
                raise ValidationError("A word is wider than the page.")
            lines.append((position, cut))
            position = cut + 1
        start = end + 1
    return lines
