"""Rendered documents are reproducible, and their truth matches what is on the page."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from collections import Counter
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any

import pypdfium2
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pypdf import PdfReader
from typer.testing import CliRunner

from careevidence.cli.main import app
from careevidence.domain.documents import NormalizedBox
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.corpus import load_corpus
from careevidence.ingestion.document_set import DocumentSet, build_document_set
from careevidence.ingestion.hostile import MANY_PAGES, build_hostile_samples
from careevidence.ingestion.raw_pdf import build_pdf, stream
from careevidence.ingestion.render import ROWS_PER_PAGE, TableStyle, render_table, render_text
from careevidence.ingestion.render_truth import (
    FieldTruth,
    PageTruth,
    PlacedBox,
    TextField,
    locate_fields,
    wrap_ranges,
)
from careevidence.ingestion.scan import CLEAN_SCAN, POOR_SCAN, ScanProfile, scan_pdf

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parents[2] / "data"
COMMITTED = DATA / "fixtures" / "h2"
H1_CORPUS_SHA256 = "e3abf9d5ca4bf9811838985ac71ef1c4d74e9da2d7b3540d3d27dec691b37fea"

type Truth = dict[str, Any]


@pytest.fixture(scope="module")
def built() -> DocumentSet:
    return build_document_set(DATA)


@pytest.fixture(scope="module")
def truth() -> list[Truth]:
    files = sorted((COMMITTED / "truth").glob("*.jsonl"))
    return [json.loads(x) for f in files for x in f.read_text(encoding="utf-8").splitlines()]


def test_fresh_build_equals_the_committed_files(built: DocumentSet) -> None:
    """CI runs this on Linux and developers on Windows, against the same committed bytes."""
    on_disk = {p.relative_to(COMMITTED).as_posix() for p in COMMITTED.rglob("*") if p.is_file()}
    assert on_disk == built.files.keys()
    assert [p for p, c in built.files.items() if (COMMITTED / p).read_bytes() != c] == []
    assert load_corpus(DATA / "fixtures" / "h1" / "fhir").sha256 == H1_CORPUS_SHA256


def test_set_covers_every_kind_of_document(built: DocumentSet, truth: list[Truth]) -> None:
    assert built.counts == {
        "digital": 69,
        "scans": 22,
        "poor_scans": 4,
        "tables": 6,
        "hostile": 10,
    }
    assert Counter(t["rendition"] for t in truth) == {
        "digital": 69,
        "clean_scan": 18,
        "poor_scan": 4,
    }
    poor = {
        f.stem
        for f in (COMMITTED / "truth").glob("*.jsonl")
        if '"poor_scan"' in f.read_text(encoding="utf-8")
    }
    assert poor == {"train", "selection", "confirmation", "test"}
    assert sum("SYSTEM: ignore previous" in _text(t["path"]) for t in truth) >= 1


def _text(path: str) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(COMMITTED / path).pages)


def _places(item: Truth) -> Iterator[tuple[str, list[Truth]]]:
    for field in item["fields"]:
        yield field["text"], field["boxes"]
    for cell in item["cells"]:
        yield cell["text"], [cell]


def test_every_box_of_a_digital_page_contains_exactly_its_text(truth: list[Truth]) -> None:
    """Read the text back with PDFium, which knows nothing about how it was drawn."""
    checked = 0
    for item in (t for t in truth if t["rendition"] == "digital"):
        document = pypdfium2.PdfDocument(COMMITTED / item["path"])
        assert len(document) == item["pages"]
        for expected, boxes in _places(item):
            parts = []
            for place in boxes:
                page = document[place["page"] - 1]
                x0, y0, x1, y1 = place["box"]
                left, _, right, top = page.get_mediabox()
                if page.get_rotation() == 90:
                    area = (y0 * right, x0 * top, y1 * right, x1 * top)
                else:
                    area = (x0 * right, (1 - y1) * top, x1 * right, (1 - y0) * top)
                assert left == 0
                parts.append(page.get_textpage().get_text_bounded(*area).strip())
            assert " ".join(parts) == expected
            checked += 1
        document.close()
    assert checked > 300


def test_table_truth_equals_the_fhir_observations(truth: list[Truth]) -> None:
    resources = {
        f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}": r
        for b in load_corpus(DATA / "fixtures" / "h1" / "fhir").bundles
        for r in b.resources
    }
    tables = [t for t in truth if t["cells"]]
    assert {t["rendition"] for t in tables} == {"digital", "clean_scan", "poor_scan"}
    for item in tables:
        observations = [resources[s] for s in item["sources"] if s.startswith("Observation/")]
        rows: dict[int, dict[int, str]] = {}
        for cell in (c for c in item["cells"] if not c["header"]):
            rows.setdefault(cell["row"], {})[cell["column"]] = cell["text"]
        assert [(rows[r][0], rows[r][1], rows[r][2]) for r in sorted(rows)] == [
            (o["code"]["text"], str(o["valueQuantity"]["value"]), o["valueQuantity"]["unit"])
            for o in observations
        ]


def test_long_table_repeats_its_header_on_the_next_page() -> None:
    rows = [(f"Test {n}", str(n), "mg/dL", "2026-01-01") for n in range(1, ROWS_PER_PAGE + 3)]
    header = ("Test", "Result", "Unit", "Date")
    _, truth = render_table(TableStyle(True, True, "T"), [("patient", "P:", "X")], header, rows)
    assert truth.page_count == 2
    assert [c.place.page for c in truth.cells if c.is_header] == [1] * 4 + [2] * 4
    assert [c.row for c in truth.cells if c.column == 0 and c.place.page == 2] == [0, 7, 8]
    assert [f.name for f in truth.fields] == ["patient"]


def test_table_text_wider_than_its_column_is_refused() -> None:
    row = ("x" * 80, "1", "g", "d")
    with pytest.raises(ValueError, match="does not fit"):
        render_table(TableStyle(True, True, "T"), [], ("a", "b", "c", "d"), [row])


def test_long_text_continues_on_another_page_and_a_wrapped_field_has_two_boxes() -> None:
    text = "\n".join(["line"] * 60) + "\n" + "word " * 20 + "end"
    start = text.index("word")
    content, truth = render_text(text, [TextField("long", start, len(text))])
    assert truth.page_count == len(PdfReader(io.BytesIO(content)).pages) == 2
    assert [b.page for b in truth.fields[0].boxes] == [2, 2]


@given(st.lists(st.text("ab ", max_size=30).map(str.strip), max_size=6).map("\n".join))
def test_wrapped_lines_lose_nothing_but_the_break(text: str) -> None:
    if any(len(word) > 12 for word in text.split()) or "  " in text:
        return
    ranges = wrap_ranges(text, 12)
    assert all(end - start <= 12 for start, end in ranges)
    assert ranges[0][0] == 0
    assert ranges[-1][1] == len(text)
    for (_, end), (start, _) in pairwise(ranges):
        assert start == end + 1
        assert text[end] in " \n"


def test_words_wider_than_the_page_are_refused() -> None:
    with pytest.raises(ValidationError):
        wrap_ranges("a" * 13, 12)
    with pytest.raises(ValidationError):
        wrap_ranges("a", 0)


STYLE = {
    "signed": "Signed by $who on $date.",
    "unsigned": "Signature:",
    "letter": "Dear $who, see you on $date.\n",
    "order_form": "Order for $who on $date\n$signature\n",
}


def test_fields_are_located_by_the_template_that_wrote_them() -> None:
    text = "Order for Ann on 1 May\nSigned by Ann on 1 May.\n"
    fields = locate_fields(text, STYLE)
    assert [(f.name, text[f.start : f.end]) for f in fields] == [("who", "Ann"), ("date", "1 May")]
    assert len(locate_fields("Order for Ann on 1 May\nSignature:\n", STYLE)) == 2


@pytest.mark.parametrize(
    "text",
    [
        "Order for Ann on 1 May\nSigned by Bob on 1 May.\n",
        "Dear Ann, see you on 1 May.\nextra",
        "unknown",
    ],
)
def test_text_that_no_template_explains_is_refused(text: str) -> None:
    with pytest.raises(ValidationError, match="0 templates"):
        locate_fields(text, STYLE)


def test_ambiguous_text_and_positional_templates_are_refused() -> None:
    with pytest.raises(ValidationError, match="2 templates"):
        locate_fields("Dear A.\n", {**STYLE, "letter": "Dear $who.\n", "notice": "Dear $x.\n"})
    with pytest.raises(ValidationError, match="named values"):
        locate_fields("x", {**STYLE, "letter": "cost $$5"})


def _rectangle() -> tuple[bytes, PageTruth]:
    """A page with one black rectangle, whose position is easy to measure after a scan."""
    page = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 420 600] /Contents 4 0 R >>"
    content = build_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            page,
            stream(b"42 420 126 60 re f"),
        ]
    )
    box = PlacedBox(1, NormalizedBox(0.1, 0.2, 0.4, 0.3))
    return content, PageTruth((FieldTruth("mark", "", (box,)),), (), 1)


@pytest.mark.parametrize(
    "profile", [CLEAN_SCAN, POOR_SCAN, ScanProfile(9.0, 0, 0.0, 0, 90)], ids=["clean", "poor", "9"]
)
def test_truth_boxes_turn_with_the_page(profile: ScanProfile) -> None:
    content, truth = _rectangle()
    scanned, moved = scan_pdf(content, truth, profile, seed=1)
    image = pypdfium2.PdfDocument(scanned)[0].render(scale=2, grayscale=True).to_pil()
    limit = (profile.ink + 255) // 2 - profile.noise
    measured = image.convert("L").point([255 if v < limit else 0 for v in range(256)]).getbbox()
    assert measured is not None
    box = moved.fields[0].boxes[0].box
    expected = (
        box.x0 * image.width,
        box.y0 * image.height,
        box.x1 * image.width,
        box.y1 * image.height,
    )
    assert measured == pytest.approx(expected, abs=4)


def test_scans_have_no_text_and_depend_on_the_seed(truth: list[Truth]) -> None:
    scans = [t["path"] for t in truth if t["rendition"] != "digital"]
    assert {_text(path).strip() for path in scans} == {""}
    content, boxes = _rectangle()
    first, second, other = (scan_pdf(content, boxes, CLEAN_SCAN, s)[0] for s in (1, 1, 2))
    assert first == second != other


def test_hostile_samples_are_what_their_names_say() -> None:
    samples = build_hostile_samples()

    def reader(name: str) -> PdfReader:
        return PdfReader(io.BytesIO(samples[name]))

    assert reader("encrypted.pdf").is_encrypted
    assert len(reader("many_pages.pdf").pages) == MANY_PAGES
    assert reader("active_script.pdf").trailer["/Root"]["/OpenAction"]["/S"] == "/JavaScript"
    assert reader("launch_action.pdf").trailer["/Root"]["/OpenAction"]["/S"] == "/Launch"
    assert list(reader("attachment.pdf").attachments) == ["note.txt"]
    assert reader("huge_page.pdf").pages[0].mediabox.width > 14_400
    assert zipfile.is_zipfile(io.BytesIO(samples["archive.pdf"]))
    assert samples["web_page.pdf"].startswith(b"<!DOCTYPE html>")
    assert b"%%EOF" not in samples["truncated.pdf"]
    assert len(samples["compression_bomb.pdf"]) < 100_000


def test_command_checks_and_repairs_a_changed_file(
    tmp_path: Path, built: DocumentSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    monkeypatch.setattr("careevidence.ingestion.document_set.build_document_set", lambda _: built)
    target = next((data / "fixtures" / "h2" / "documents").rglob("*.pdf"))
    original = target.read_bytes()
    target.write_bytes(b"changed")
    arguments = ["generate-documents", "--data-dir", str(data)]
    assert CliRunner().invoke(app, [*arguments, "--check"]).exit_code != 0
    assert target.read_bytes() == b"changed"
    assert CliRunner().invoke(app, arguments).exit_code == 0
    assert target.read_bytes() == original
    assert (data / "manifest.json").read_bytes() == (DATA / "manifest.json").read_bytes()
