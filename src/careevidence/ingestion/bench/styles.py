"""The writing styles of CareEvidenceBench. Each cluster has one of its own.

A style is hand-written wording for every kind of document. The generator only fills in the
values, so two clusters never share a sentence.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path
from string import Template

from careevidence.domain.bench import CellRange
from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require, require_domain_id

MINIMUM_REMARKS = 10


class Language(StrEnum):
    ENGLISH = "en"
    PORTUGUESE = "pt"


# What the text of a record says where the page cannot be read.
ILLEGIBLE: Mapping[Language, str] = {
    Language.ENGLISH: "[illegible]",
    Language.PORTUGUESE: "[ilegível]",
}


class TextKind(StrEnum):
    """What a style can write.

    A pending notice names the service and says that nobody signed. It looks like the form and
    proves nothing. A daily entry fills a dense chart.
    """

    REFERRAL_FORM = "referral_form"
    ORDER_FORM = "order_form"
    VISIT_NOTE = "visit_note"
    LETTER = "letter"
    PENDING_NOTICE = "pending_notice"
    INJECTION = "injection"
    DAILY_ENTRY = "daily_entry"


_FORM = frozenset({"patient", "birth_date", "service", "date", "reference", "signature"})
_LETTER = frozenset({"patient", "date"})
_SLOTS: Mapping[TextKind, frozenset[str]] = {
    TextKind.REFERRAL_FORM: _FORM,
    TextKind.ORDER_FORM: _FORM,
    TextKind.VISIT_NOTE: _LETTER | {"practitioner", "reference"},
    TextKind.LETTER: _LETTER,
    TextKind.PENDING_NOTICE: _LETTER | {"service", "reference"},
    TextKind.INJECTION: _LETTER,
    TextKind.DAILY_ENTRY: _LETTER | {"body", "reference"},
}
_SIGNED_SLOTS = frozenset({"practitioner", "date"})


@dataclass(frozen=True, slots=True)
class DocumentValues:
    """What the generator fills in."""

    patient: str
    birth_date: date
    practitioner: str
    service: str
    written_on: date
    number: str


@dataclass(frozen=True, slots=True)
class WritingStyle:
    """One style. Its ID says nothing about the split or the cases that use it."""

    style_id: str
    language: Language
    date_format: str
    signed: str
    unsigned: str
    reference: str
    report_conclusion: str
    remarks: tuple[str, ...]
    texts: Mapping[TextKind, str] = field(repr=False)

    def __post_init__(self) -> None:
        require_domain_id(self.style_id)
        require(self.texts.keys() == set(TextKind), "A style writes every kind of document.")
        for kind, text in self.texts.items():
            _require_slots(text, _SLOTS[kind])
        _require_slots(self.signed, _SIGNED_SLOTS)
        _require_slots(self.reference, frozenset({"number"}))
        for text in (self.unsigned, self.report_conclusion, *self.remarks):
            require(bool(text.strip()), "A style has no empty text.")
            _require_slots(text, frozenset())
        require(
            len(set(self.remarks)) == len(self.remarks) >= MINIMUM_REMARKS,
            "A style needs enough different remarks.",
        )
        require(
            self.format_date(date(2026, 3, 4)) != self.format_date(date(2026, 4, 3)),
            "A date format tells the day from the month.",
        )

    def format_date(self, value: date) -> str:
        return value.strftime(self.date_format)

    def signature(self, values: DocumentValues, *, signed: bool) -> str:
        """Return the line that says whether the document is signed."""
        return Template(self.signed if signed else self.unsigned).substitute(
            practitioner=values.practitioner, date=self.format_date(values.written_on)
        )

    def read_number(self, text: str) -> str:
        """Find the number that this style printed on a document."""
        before, after = (re.escape(part) for part in self.reference.split("$number"))
        found = re.findall(rf"{before}(\d+){after}", text)
        require(len(found) == 1, "A document has one number.")
        return str(found[0])

    def write(
        self,
        kind: TextKind,
        values: DocumentValues,
        *,
        signed: bool = False,
        illegible: bool = False,
        remarks: Sequence[int] = (),
    ) -> str:
        """Write one document. Only a form can be signed, and only a daily entry has remarks."""
        form = "signature" in _SLOTS[kind]
        require(form or not (signed or illegible), "Only a form can be signed.")
        require(not (signed and illegible), "A signature is readable or not.")
        require(
            bool(remarks) == (kind is TextKind.DAILY_ENTRY),
            "A daily entry, and nothing else, has remarks.",
        )
        slots = {
            "patient": values.patient,
            "birth_date": self.format_date(values.birth_date),
            "practitioner": values.practitioner,
            "service": values.service,
            "date": self.format_date(values.written_on),
            "reference": Template(self.reference).substitute(number=values.number),
            "signature": (
                ILLEGIBLE[self.language] if illegible else self.signature(values, signed=signed)
            ),
            "body": self._body(remarks),
        }
        return Template(self.texts[kind]).substitute(slots)

    def table_of(self, kind: TextKind, text: str) -> tuple[CellRange, ...]:
        """Read a written form as a table of two columns: what the style prints, and the value.

        Every line with a value is a row. The other lines stay outside of the table.
        """
        templates, lines = self.texts[kind].split("\n"), text.split("\n")
        require(len(templates) == len(lines), "A value has more than one line.")
        filled = [index for index, line in enumerate(templates) if "$" in line]
        first, last = filled[0], filled[-1]
        between = set(range(first, last)) - set(filled)
        require(not any(lines[i].strip() for i in between), "The rows of a table are together.")
        cells = []
        for row, index in enumerate(filled):
            start = sum(len(line) + 1 for line in lines[:index])
            label = templates[index].split("$", 1)[0]
            require(lines[index].startswith(label), "The text was not written by its style.")
            for column, (begin, end) in enumerate(((0, len(label)), (len(label), None))):
                piece = lines[index][begin:end]
                if piece.strip():
                    at = start + begin + len(piece) - len(piece.lstrip())
                    cells.append(CellRange(row, column, piece.strip(), at, at + len(piece.strip())))
        return tuple(cells)

    def _body(self, remarks: Sequence[int]) -> str:
        chosen = [self.remarks[index] for index in remarks]
        joiner = " " if all(text.endswith((".", "!", "?")) for text in chosen) else "; "
        return joiner.join(chosen)


def _require_slots(text: str, expected: frozenset[str]) -> None:
    template = Template(text)
    require(
        template.is_valid() and set(template.get_identifiers()) == expected,
        "A text uses exactly the values of its kind.",
    )


def load_styles(directory: Path) -> dict[str, WritingStyle]:
    """Read every style, in the order of the IDs. The file name is the ID."""
    styles = {path.stem: _load(path) for path in sorted(directory.glob("*.json"))}
    require(bool(styles), "The style directory is empty.")
    return styles


def _load(path: Path) -> WritingStyle:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        texts = {kind: payload.pop(kind.value) for kind in TextKind}
        remarks = tuple(payload.pop("remarks"))
        language = Language(payload.pop("language"))
        return WritingStyle(path.stem, language, texts=texts, remarks=remarks, **payload)
    except (KeyError, TypeError, ValueError, AttributeError, ValidationError) as error:
        raise ValidationError(f"Malformed style file {path.name}.") from error
