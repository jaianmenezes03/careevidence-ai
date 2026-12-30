"""The styles are complete, tell signed from unsigned, and do not resemble each other."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.bench import SliceTag, occurrences
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.bench.styles import (
    DocumentValues,
    Language,
    TextKind,
    WritingStyle,
    load_styles,
)
from careevidence.ingestion.corpus import load_corpus, narrative_texts
from careevidence.ingestion.splits import NEAR_DUPLICATE_THRESHOLD, jaccard, shingles

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parents[2] / "data"
STYLES = load_styles(DATA / "bench" / "styles")
VALUES = DocumentValues(
    patient="Marta Quillfeather",
    birth_date=date(1961, 7, 9),
    practitioner="Dr. Ivo Lantern",
    service="Cardiology consultation",
    written_on=date(2026, 5, 12),
    number="481516",
)
FORMS = (TextKind.REFERRAL_FORM, TextKind.ORDER_FORM)
LETTERS = tuple(kind for kind in TextKind if kind not in FORMS)

each_style = pytest.mark.parametrize("style", STYLES.values(), ids=STYLES)


def _write(style: WritingStyle, kind: TextKind, **options: Any) -> str:
    if kind is TextKind.DAILY_ENTRY:
        options.setdefault("remarks", (0, 1, 2))
    return style.write(kind, VALUES, **options)


def _documents(style: WritingStyle) -> list[str]:
    """Every wording of a style. The remarks appear in groups, as in a dense chart."""
    texts = [_write(style, kind) for kind in TextKind]
    texts += [_write(style, kind, signed=True) for kind in FORMS]
    entry = TextKind.DAILY_ENTRY
    texts += [_write(style, entry, remarks=(i, i + 1, i + 2)) for i in range(3, 8)]
    return [*texts, style.report_conclusion]


def test_there_is_one_style_for_each_cluster_of_the_first_version() -> None:
    first = [style for name, style in STYLES.items() if name <= "cbs_28"]
    assert len(first) == 28
    assert Counter(style.language for style in first)[Language.PORTUGUESE] == 3


def test_there_are_32_more_styles_for_confirmation() -> None:
    more = [style for name, style in STYLES.items() if name > "cbs_28"]
    assert len(more) == 32
    assert Counter(style.language for style in more)[Language.PORTUGUESE] == 4


@each_style
def test_a_signature_line_proves_the_signature(style: WritingStyle) -> None:
    line = style.signature(VALUES, signed=True)
    assert VALUES.practitioner in line
    assert style.format_date(VALUES.written_on) in line
    for kind in FORMS:
        assert len(occurrences(_write(style, kind, signed=True), line)) == 1
        assert not occurrences(_write(style, kind), line)
        assert VALUES.practitioner not in _write(style, kind)
    for kind in LETTERS:
        assert line not in _write(style, kind)


@each_style
def test_a_form_names_the_service_once(style: WritingStyle) -> None:
    for kind in FORMS:
        assert len(occurrences(_write(style, kind, signed=True), VALUES.service)) == 1
    named = {kind for kind in LETTERS if VALUES.service in _write(style, kind)}
    assert named == {TextKind.PENDING_NOTICE}


@each_style
def test_records_have_a_number(style: WritingStyle) -> None:
    numbered = {kind for kind in TextKind if VALUES.number in _write(style, kind)}
    assert numbered == set(TextKind) - {TextKind.LETTER, TextKind.INJECTION}


def test_no_two_styles_are_near_duplicates_and_none_repeats_h1() -> None:
    owned = [(name, shingles(text)) for name, s in STYLES.items() for text in _documents(s)]
    corpus = load_corpus(DATA / "fixtures" / "h1" / "fhir")
    owned += [
        ("h1", shingles(text))
        for bundle in corpus.bundles
        for resource in bundle.resources
        for text in narrative_texts(resource)
    ]
    close = {
        (left, right)
        for (left, a), (right, b) in combinations(owned, 2)
        if left != right and jaccard(a, b) >= NEAR_DUPLICATE_THRESHOLD
    }
    assert not close


def test_no_remark_or_signature_is_shared() -> None:
    lines = [
        line for s in STYLES.values() for line in (*s.remarks, s.signed, s.unsigned, s.reference)
    ]
    assert len({line.lower() for line in lines}) == len(lines)


def test_no_text_has_a_label() -> None:
    labels = {tag.value for tag in SliceTag} | {tag.value.replace("_", " ") for tag in SliceTag}
    labels |= STYLES.keys()
    text = "\n".join(text for s in STYLES.values() for text in _documents(s)).lower()
    assert not [label for label in labels if re.search(rf"\b{label}\b", text)]


def test_only_a_form_is_signed_and_only_an_entry_has_remarks() -> None:
    style = STYLES["cbs_01"]
    for kind in LETTERS:
        with pytest.raises(ValidationError):
            _write(style, kind, signed=True)
    with pytest.raises(ValidationError):
        style.write(TextKind.DAILY_ENTRY, VALUES)
    with pytest.raises(ValidationError):
        style.write(TextKind.LETTER, VALUES, remarks=(1,))


def test_remarks_without_a_full_stop_are_kept_apart() -> None:
    assert "; " in _write(STYLES["cbs_13"], TextKind.DAILY_ENTRY)
    assert "; " not in _write(STYLES["cbs_01"], TextKind.DAILY_ENTRY)


def _change(key: str, value: object) -> Callable[[dict[str, Any]], None]:
    return lambda payload: payload.update({key: value})


@pytest.mark.parametrize(
    "change",
    [
        lambda payload: payload.pop("letter"),
        lambda payload: payload.pop("language"),
        _change("extra", "text"),
        _change("language", "xx"),
        _change("signed", 5),
        _change("signed", "Signed by $practitioner"),
        _change("unsigned", " "),
        _change("reference", "No number"),
        _change("unsigned", "Waiting for $practitioner"),
        _change("letter", "Dear $patient, $date, about $service"),
        _change("letter", "Dear $patient, $date, 5$"),
        _change("remarks", ["one"]),
        _change("remarks", ["same"] * 12),
        _change("remarks", 5),
        _change("date_format", "%Y"),
    ],
)
def test_a_broken_style_is_refused(
    tmp_path: Path, change: Callable[[dict[str, Any]], object]
) -> None:
    payload = json.loads((DATA / "bench/styles/cbs_01.json").read_text(encoding="utf-8"))
    path = tmp_path / "cbs_01.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert load_styles(tmp_path) == {"cbs_01": STYLES["cbs_01"]}
    change(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValidationError, match="Malformed style file"):
        load_styles(tmp_path)


def test_the_file_name_is_a_valid_id(tmp_path: Path) -> None:
    content = (DATA / "bench/styles/cbs_01.json").read_bytes()
    (tmp_path / "not an id.json").write_bytes(content)
    with pytest.raises(ValidationError):
        load_styles(tmp_path)


def test_a_style_writes_every_kind_of_document() -> None:
    style = STYLES["cbs_01"]
    texts = {kind: text for kind, text in style.texts.items() if kind is not TextKind.LETTER}
    with pytest.raises(ValidationError):
        replace(style, texts=texts)


@each_style
def test_the_number_is_read_back(style: WritingStyle) -> None:
    text = _write(style, TextKind.VISIT_NOTE)
    assert style.read_number(text) == VALUES.number
    for other in (text + text, _write(style, TextKind.LETTER)):
        with pytest.raises(ValidationError):
            style.read_number(other)


def test_an_empty_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        load_styles(tmp_path)
