"""The parser contract on recorded output, and the rules applied to what a parser reports."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from careevidence.adapters.parsing import DoclingParser, RecordedParser
from careevidence.adapters.parsing.output import parse_output
from careevidence.adapters.parsing.tables import KNOWN_UNITS
from careevidence.domain.documents import BlockKind, ParsedDocument, TableCell
from careevidence.domain.errors import NotFoundError, QuarantineError, QuarantineReason
from careevidence.domain.ports import DocumentParserPort
from careevidence.ingestion.pdf_inspection import inspect_pdf
from tests.contract.parser_contract import CONTENT, RECORDINGS, ParserContract

pytestmark = pytest.mark.contract


def recorded(name: str) -> dict[str, Any]:
    output: dict[str, Any] = json.loads((RECORDINGS / f"{name}.json").read_text("utf-8"))["output"]
    return output


def convert(output: dict[str, Any]) -> ParsedDocument:
    return parse_output(json.dumps(output).encode())


def cells_of(output: dict[str, Any]) -> dict[tuple[int, int], TableCell]:
    return {(c.row, c.column): c for b in convert(output).blocks for c in b.cells}


def with_confidence(name: str, confidence: float) -> dict[str, Any]:
    output = recorded(name)
    for cell in output["items"][-2]["cells"]:
        cell["confidence"] = confidence
    return output


class TestRecordedParser(ParserContract):
    @pytest.fixture
    def parser(self) -> DocumentParserPort:
        return RecordedParser.from_directory(RECORDINGS)


class TestDoclingParserWithRecordedAnswer(ParserContract):
    """The real adapter and sandbox, with a small program that answers with the recording."""

    @pytest.fixture
    def parser(self, tmp_path: Path) -> DocumentParserPort:
        answer = tmp_path / "answer.json"
        answer.write_text(json.dumps(recorded("digital")), encoding="utf-8")
        code = (
            "import sys; assert sys.stdin.buffer.read().startswith(b'%PDF-'); "
            f"sys.stdout.write(open({str(answer)!r}).read())"
        )
        return DoclingParser([sys.executable, "-I", "-c", code])


def test_the_recorded_document_passes_the_intake_inspection() -> None:
    assert inspect_pdf(CONTENT) == 1


def test_a_document_without_a_recording_is_an_error() -> None:
    with pytest.raises(NotFoundError):
        RecordedParser({}).parse(CONTENT, "application/pdf")


def test_a_misread_unit_is_kept_as_read_and_marked_for_review() -> None:
    # The OCR score of this page was 0.997, and "g/dL" was read as "7p/6".
    cells = cells_of(with_confidence("scan", 0.997))
    assert cells[1, 2].text == "7p/6"
    assert {position for position, cell in cells.items() if cell.needs_review} == {(1, 2)}


@pytest.mark.parametrize("header", ["Unit", "Remarks"])
def test_a_unit_column_is_found_by_its_header_or_by_its_content(header: str) -> None:
    output = with_confidence("scan", 0.997)
    cells = output["items"][-2]["cells"]
    for cell in cells:
        if cell["column"] == 2:
            cell["text"] = header if cell["row"] == 0 else "7p/6"
    if header == "Remarks":
        cells[-2]["text"] = "mmol/L"
    built = cells_of(output)
    assert built[1, 2].needs_review
    assert not built[1, 1].needs_review


@pytest.mark.parametrize(
    ("confidence", "review"), [(0.89, True), (0.9, False), (None, True), (float("nan"), True)]
)
def test_low_or_missing_confidence_asks_for_review(confidence: float | None, review: bool) -> None:
    output = recorded("digital")
    output["items"][-2]["cells"][5]["confidence"] = confidence
    assert cells_of(output)[1, 1].needs_review is review


def test_a_first_row_with_numbers_is_data_even_when_flagged() -> None:
    output = recorded("scan")
    table = output["items"][-2]
    table["cells"] = [c for c in table["cells"] if c["row"] == 1]
    for cell in table["cells"]:
        cell.update(row=0, header=True)
    assert not any(cell.is_header for cell in cells_of(output).values())


def test_known_units_cover_the_synthetic_corpus() -> None:
    lines = Path("data/fixtures/h2/truth/train.jsonl").read_text("utf-8").splitlines()
    cells = [cell for line in lines for cell in json.loads(line)["cells"]]
    units = {cell["text"] for cell in cells if cell["column"] == 2 and not cell["header"]}
    assert units
    assert units <= KNOWN_UNITS


def test_empty_items_are_skipped_and_empty_cells_may_have_no_box() -> None:
    output = recorded("digital")
    output["items"][1]["text"] = "  "
    output["items"][-2]["cells"][5].update(text="", box=None, origin=None)
    parsed = convert(output)
    assert len(parsed.blocks) == len(output["items"]) - 1
    assert (1, 1) not in cells_of(output)


def _broken() -> list[tuple[str, dict[str, Any]]]:
    base = recorded("digital")
    changes: list[tuple[str, Any]] = [
        ("another contract", lambda o: o.update(contract=2)),
        ("extra field", lambda o: o.update(note="x")),
        ("no pages", lambda o: o.update(pages=[], items=[])),
        ("repeated page", lambda o: o["pages"].append(o["pages"][0])),
        ("unknown page", lambda o: o["items"][0].update(page=2)),
        ("unknown label", lambda o: o["items"][0].update(label="novelty")),
        ("unknown origin", lambda o: o["items"][0].update(origin="CENTER")),
        ("box outside the page", lambda o: o["items"][0].update(box=[72, 709, 900, 723])),
        ("table without cells", lambda o: o["items"][-2].update(cells=[])),
        ("text without a box", lambda o: o["items"][-2]["cells"][5].update(box=None)),
        ("repeated cell", lambda o: o["items"][-2]["cells"][5].update(row=0)),
        ("impossible confidence", lambda o: o["items"][0].update(confidence=2.0)),
        ("number as text", lambda o: o["items"][-2]["cells"][5].update(text=7.2)),
    ]
    broken = []
    for name, change in changes:
        output = copy.deepcopy(base)
        change(output)
        broken.append((name, output))
    return broken


@pytest.mark.parametrize(("name", "output"), _broken(), ids=[name for name, _ in _broken()])
def test_output_that_breaks_the_contract_is_refused(name: str, output: dict[str, Any]) -> None:
    with pytest.raises(QuarantineError) as caught:
        convert(output)
    assert caught.value.reason is QuarantineReason.PARSER_OUTPUT_INVALID, name
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("output", [b"", b"warning\n{}", b"\xff", b"[" * 100_000])
def test_output_that_is_not_json_is_refused(output: bytes) -> None:
    with pytest.raises(QuarantineError):
        parse_output(output)


def test_the_scan_keeps_every_cell_in_order() -> None:
    parsed = convert(recorded("scan"))
    (table,) = [block for block in parsed.blocks if block.kind is BlockKind.TABLE]
    assert [(c.row, c.column) for c in table.cells] == [(r, c) for r in range(5) for c in range(4)]
