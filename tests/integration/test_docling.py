"""The real parser in its container with no network. A missing image or model fails, never skips.

Run it with ``uv run poe parser-models``, ``uv run poe parser-build`` and
``uv run poe test-documents``. The workflow ``Document Parser`` does the same.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from careevidence.adapters.parsing import DoclingParser, ParserContainer
from careevidence.adapters.parsing.output import parse_output
from careevidence.domain.documents import DocumentBlock, ParsedDocument
from careevidence.domain.errors import QuarantineError, UpstreamUnavailableError
from careevidence.domain.ports import DocumentParserPort
from tests.contract.parser_contract import CONTENT, RECORDINGS, ParserContract, rows_of

pytestmark = pytest.mark.integration

TAG = "careevidence-parser:local"
MODELS = Path(".local/parser-models")
# The answers of this run, ready to be committed as recordings.
ANSWERS = Path(".local/parser-recordings")
H2 = Path("data/fixtures/h2")
LAB = "documents/tenant_alpha/patient_syn_02/labdoc_syn_02.v1"
DOCUMENTS = {
    "digital": RECORDINGS / "digital.pdf",
    "h2_digital": H2 / f"{LAB}.r1.pdf",
    "h2_scan": H2 / f"{LAB}.r2.pdf",
}
RECORDED = ("digital",)
BOX_TOLERANCE = 0.005  # recordings made by hand are rounded to whole points


def _run(command: list[str]) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout  # noqa: S603


@pytest.fixture(scope="module")
def container() -> ParserContainer:
    image = _run(["docker", "image", "inspect", "--format", "{{.Id}}", TAG]).strip()
    return ParserContainer(image, MODELS)


@pytest.fixture(scope="module")
def answer(container: ParserContainer) -> Callable[[str], ParsedDocument]:
    """Parse each document once, because a page takes seconds."""

    @cache
    def parse(name: str) -> ParsedDocument:
        content = DOCUMENTS[name].read_bytes()
        output = container.run(content)
        record = {
            "document_sha256": hashlib.sha256(content).hexdigest(),
            "output": json.loads(output),
        }
        ANSWERS.mkdir(parents=True, exist_ok=True)
        text = json.dumps(record, indent=1, ensure_ascii=False) + "\n"
        (ANSWERS / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
        return parse_output(output)

    return parse


class TestRealParser(ParserContract):
    @pytest.fixture(scope="class")
    def parser(self, container: ParserContainer) -> DocumentParserPort:
        return DoclingParser(container.run)

    @pytest.fixture(scope="class")
    def parsed(self, answer: Callable[[str], ParsedDocument]) -> ParsedDocument:
        return answer("digital")


def _truth(path: Path) -> dict[str, Any]:
    lines = (H2 / "truth/train.jsonl").read_text("utf-8").splitlines()
    wanted = path.relative_to(H2).as_posix()
    (record,) = [record for line in lines if (record := json.loads(line))["path"] == wanted]
    return record


def test_every_cell_of_a_digital_document_is_exact(
    answer: Callable[[str], ParsedDocument],
) -> None:
    parsed = answer("h2_digital")
    truth = _truth(DOCUMENTS["h2_digital"])
    rows: dict[int, list[str]] = {}
    for cell in truth["cells"]:
        rows.setdefault(cell["row"], []).append(cell["text"])
    assert rows_of(parsed) == list(rows.values())
    # Each value is where the document shows it, so a citation points at the right cell.
    boxes = {(c.row, c.column): c.box.as_tuple() for b in parsed.blocks for c in b.cells}
    for cell in truth["cells"]:
        x0, y0, x1, y1 = cell["box"]
        left, top, right, bottom = boxes[cell["row"], cell["column"]]
        assert left <= (x0 + x1) / 2 <= right
        assert top <= (y0 + y1) / 2 <= bottom


def test_no_cell_of_a_scan_is_trusted_by_default(
    answer: Callable[[str], ParsedDocument],
) -> None:
    """The parser gives no score for a cell, so a person has to look at each one."""
    parsed = answer("h2_scan")
    cells = [cell for block in parsed.blocks for cell in block.cells]
    assert len(parsed.pages) == 1
    assert cells and all(cell.needs_review for cell in cells)


@pytest.mark.parametrize("name", RECORDED)
def test_the_recordings_are_what_the_parser_answers(
    answer: Callable[[str], ParsedDocument], name: str
) -> None:
    recorded = json.loads((RECORDINGS / f"{name}.json").read_text("utf-8"))["output"]
    expected, found = parse_output(json.dumps(recorded).encode()), answer(name)
    assert found.parser_version == expected.parser_version
    assert found.pages == expected.pages
    assert list(map(_content, found.blocks)) == list(map(_content, expected.blocks))
    for block, other in zip(found.blocks, expected.blocks, strict=True):
        assert block.box.as_tuple() == pytest.approx(other.box.as_tuple(), abs=BOX_TOLERANCE)


def _content(block: DocumentBlock) -> tuple[object, ...]:
    cells = [(cell.row, cell.column, cell.text, cell.is_header) for cell in block.cells]
    return block.kind, block.page, block.text, cells


@pytest.mark.parametrize("problem", ["missing", "changed"])
def test_a_missing_or_changed_model_is_an_outage(container: ParserContainer, problem: str) -> None:
    """All the other files are right, so only this one can stop the parser."""
    models = MODELS.with_name(f"parser-models-{problem}")
    shutil.rmtree(models, ignore_errors=True)
    shutil.copytree(MODELS, models, copy_function=os.link)
    try:
        (wrong,) = models.glob("RapidOcr/*rec_small.onnx")
        wrong.unlink()
        if problem == "changed":
            wrong.write_bytes(b"changed")
        with pytest.raises(UpstreamUnavailableError):
            ParserContainer(container.image, models).run(CONTENT)
    finally:
        shutil.rmtree(models)


def test_an_image_that_does_not_exist_is_an_outage() -> None:
    with pytest.raises(UpstreamUnavailableError):
        ParserContainer(f"sha256:{'0' * 64}", MODELS).run(CONTENT)


def test_a_file_the_parser_cannot_read_counts_against_the_document(
    container: ParserContainer,
) -> None:
    with pytest.raises(QuarantineError):
        container.run(b"%PDF-1.7 broken")


def test_the_container_has_only_the_loopback_interface(container: ParserContainer) -> None:
    """The control shows that the same command would see a network without the option."""
    probe = "import socket; print(sorted(name for _, name in socket.if_nameindex()))"
    command = [*container._command("careevidence-parser-probe")[:-1], "-c", probe]
    assert "--network=none" in command
    open_command = [part for part in command if part != "--network=none"]
    found = [_run(each) for each in (command, open_command)]
    assert "lo" in found[0] and "eth" not in found[0]
    assert "eth0" in found[1]


def test_no_container_is_left_behind() -> None:
    names = "name=careevidence-parser-"
    assert _run(["docker", "ps", "--all", "--quiet", "--filter", names]) == ""
