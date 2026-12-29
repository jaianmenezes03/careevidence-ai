"""The parser contract on recorded output, and the rules applied to what a parser reports."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
import threading
from dataclasses import replace
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from careevidence.adapters.config import Settings
from careevidence.adapters.parsing import (
    DoclingParser,
    ParserContainer,
    RecordedParser,
    open_docling_parser,
)
from careevidence.adapters.parsing import container as container_module
from careevidence.adapters.parsing.output import parse_output
from careevidence.adapters.parsing.tables import KNOWN_UNITS
from careevidence.domain.documents import BlockKind, ParsedDocument, TableCell
from careevidence.domain.errors import (
    NotFoundError,
    ProcessingStoppedError,
    QuarantineError,
    QuarantineReason,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.domain.ports import DocumentParserPort
from careevidence.ingestion.pdf_inspection import inspect_pdf
from careevidence.ingestion.sandbox import SandboxLimits
from careevidence.telemetry.logging import configure_logging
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


# Stands for the Docker client: it records its arguments and answers with a prepared file.
FAKE_DOCKER = """
import json, pathlib, sys, time
folder = pathlib.Path(__file__).parent
with (folder / "calls.jsonl").open("a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1] == "rm":
    sys.exit((folder / "rm_fails").exists())
if (folder / "never_ready").exists():
    sys.exit(125)
if (folder / "hangs_early").exists():
    time.sleep(60)
sys.stdout.buffer.write(b"ready\\n")
sys.stdout.flush()
assert sys.stdin.buffer.read().startswith(b"%PDF-")
if (folder / "hangs").exists():
    time.sleep(60)
sys.stdout.write((folder / "answer.json").read_text("utf-8"))
sys.exit((folder / "crashes").exists())
"""
IMAGE = f"sha256:{'a' * 64}"


@pytest.fixture
def docker(tmp_path: Path) -> Path:
    (tmp_path / "docker.py").write_text(FAKE_DOCKER, encoding="utf-8")
    (tmp_path / "answer.json").write_text(json.dumps(recorded("digital")), encoding="utf-8")
    return tmp_path


def container(folder: Path, seconds: float = 20) -> ParserContainer:
    client = (sys.executable, "-I", str(folder / "docker.py"))
    return ParserContainer(IMAGE, folder, SandboxLimits(seconds, 1_000_000), client)


def calls(folder: Path) -> list[list[str]]:
    lines = (folder / "calls.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines]


class TestDoclingParserWithRecordedAnswer(ParserContract):
    """The real adapter, sandbox and container command, with a fake Docker client."""

    @pytest.fixture
    def parser(self, docker: Path) -> DocumentParserPort:
        return DoclingParser(container(docker).run)


def test_the_container_has_no_network_and_no_privileges(docker: Path) -> None:
    container(docker).run(CONTENT)
    (arguments,) = calls(docker)
    options = arguments[: arguments.index(IMAGE)]
    assert {
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--memory=4g",
        "--memory-swap=4g",
        "--log-driver=none",
    } <= set(options)
    assert next(option for option in options if "source=" in option).endswith(",readonly")
    assert arguments[arguments.index(IMAGE) + 1 :][:2] == ["--signal=KILL", "20"]


@pytest.mark.parametrize(
    ("problem", "seconds", "reason"),
    [("crashes", 20, "parser_crashed"), ("hangs", 2, "parser_timeout")],
)
def test_a_failed_container_is_removed_by_name(
    docker: Path, problem: str, seconds: float, reason: str
) -> None:
    (docker / problem).touch()
    with pytest.raises(QuarantineError) as caught:
        container(docker, seconds).run(CONTENT)
    assert caught.value.reason == reason
    started, removed = calls(docker)
    (name,) = [option.split("=")[1] for option in started if option.startswith("--name=")]
    assert removed == ["rm", "--force", name]


def test_a_stopped_container_is_removed_and_the_document_is_not_blamed(docker: Path) -> None:
    (docker / "hangs").touch()
    stop = threading.Event()
    threading.Timer(1, stop.set).start()
    with pytest.raises(ProcessingStoppedError):
        replace(container(docker, 50), stop=stop).run(CONTENT)
    assert calls(docker)[-1][:2] == ["rm", "--force"]


def test_the_parser_of_the_settings_needs_an_image_and_gets_the_stop_event(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(ValidationError, match="CAREEVIDENCE_PARSER_IMAGE"):
        open_docling_parser(Settings(parser_image=None))
    used: list[ParserContainer] = []

    def run(self: ParserContainer, _content: bytes) -> bytes:
        used.append(self)
        return json.dumps(recorded("digital")).encode()

    monkeypatch.setattr(ParserContainer, "run", run)
    stop = threading.Event()
    settings = Settings(parser_image=IMAGE, parser_models=tmp_path)
    open_docling_parser(settings, stop).parse(CONTENT, "application/pdf")
    assert (used[0].image, used[0].models) == (IMAGE, tmp_path)
    assert used[0].stop is stop


@pytest.mark.parametrize(("problem", "seconds"), [("never_ready", 20), ("hangs_early", 2)])
def test_a_parser_that_never_gets_ready_is_an_outage_and_not_a_bad_document(
    docker: Path, problem: str, seconds: float
) -> None:
    (docker / problem).touch()
    with pytest.raises(UpstreamUnavailableError):
        container(docker, seconds).run(CONTENT)
    assert calls(docker)[-1][0] == "rm"


def test_the_converter_and_the_host_agree_on_the_ready_mark() -> None:
    assert _load_converter().READY == container_module._READY


def test_a_failed_removal_is_logged_and_keeps_the_first_error(
    docker: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    (docker / "crashes").touch()
    (docker / "rm_fails").touch()
    with pytest.raises(QuarantineError) as caught:
        container(docker).run(CONTENT)
    assert caught.value.reason is QuarantineReason.PARSER_CRASHED
    assert json.loads(capsys.readouterr().out)["event"] == "parser_container_not_removed"


@pytest.mark.parametrize("image", ["parser:latest", "parser", "sha256:abc", f"--rm@{IMAGE}"])
def test_an_image_without_a_hash_is_refused(image: str, tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        ParserContainer(image, tmp_path)


def _load_converter() -> ModuleType:
    spec = importlib.util.spec_from_file_location("convert", "scripts/parser/convert.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _docling_objects(output: dict[str, Any]) -> tuple[list[Any], list[Any]]:
    """Objects with the attributes that the T2 script read from Docling."""

    def box(values: list[float] | None, origin: str) -> Any:
        if values is None:
            return None
        return SimpleNamespace(
            as_tuple=lambda: tuple(values), coord_origin=SimpleNamespace(value=origin)
        )

    def cell(c: dict[str, Any]) -> Any:
        return SimpleNamespace(
            start_row_offset_idx=c["row"],
            start_col_offset_idx=c["column"],
            text=c["text"],
            column_header=c["header"],
            bbox=box(c["box"], c["origin"]),
        )

    pages = [
        SimpleNamespace(
            page_no=p["number"], size=SimpleNamespace(width=p["width"], height=p["height"])
        )
        for p in output["pages"]
    ]
    items = []
    for i in output["items"]:
        place = SimpleNamespace(page_no=i["page"], bbox=box(i["box"], i["origin"]))
        item = SimpleNamespace(label=SimpleNamespace(value=i["label"]), prov=[place])
        if i["label"] == "table":
            item.data = SimpleNamespace(table_cells=[cell(c) for c in i["cells"]])
        else:
            item.text = i["text"]
        items.append(item)
    return pages, items


@pytest.mark.parametrize("name", ["digital", "scan"])
def test_the_converter_writes_the_contract(name: str) -> None:
    expected = recorded(name)
    pages, items = _docling_objects(expected)
    picture = SimpleNamespace(label=SimpleNamespace(value="picture"), prov=[])
    output = _load_converter().to_output(pages, [picture, *items], expected["parser_version"])
    assert json.loads(json.dumps(output)) == expected
    assert convert(output) == convert(expected)


def test_an_item_in_two_places_is_not_given_one_of_them() -> None:
    pages, items = _docling_objects(recorded("digital"))
    items[0].prov *= 2
    with pytest.raises(ValueError, match="too many values"):
        _load_converter().to_output(pages, items, "docling")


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


@pytest.mark.parametrize("name", ["h2_digital", "h2_scan"])
def test_the_recorded_h2_tables_match_the_document(name: str) -> None:
    """The scan reports the first column last in some rows, and each cell still finds its place."""
    lines = Path("data/fixtures/h2/truth/train.jsonl").read_text("utf-8").splitlines()
    wanted = "labdoc_syn_02.v1.r1.pdf" if name == "h2_digital" else "labdoc_syn_02.v1.r2.pdf"
    (truth,) = [r for line in lines if (r := json.loads(line))["path"].endswith(wanted)]
    cells = cells_of(recorded(name))
    assert {place: (cell.text, cell.is_header) for place, cell in cells.items()} == {
        (cell["row"], cell["column"]): (cell["text"], cell["header"]) for cell in truth["cells"]
    }


def test_a_space_lost_by_the_ocr_is_not_put_back() -> None:
    first = convert(recorded("h2_scan")).blocks[0]
    assert first.text.endswith("Date of birth 08 091963")


def test_the_scan_keeps_every_cell_in_order() -> None:
    parsed = convert(recorded("scan"))
    (table,) = [block for block in parsed.blocks if block.kind is BlockKind.TABLE]
    assert [(c.row, c.column) for c in table.cells] == [(r, c) for r in range(5) for c in range(4)]
