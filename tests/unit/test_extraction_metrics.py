"""The extraction scores, checked against cases computed by hand."""

from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from careevidence.adapters.parsing.output import parse_output
from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
    TableCell,
)

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def metrics(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(ROOT / "scripts" / "eval"))
    return importlib.import_module("extraction_metrics")


@pytest.fixture
def report(metrics: ModuleType) -> ModuleType:
    return importlib.import_module("extraction_report")


def paragraph(text: str, top: float = 0.0) -> DocumentBlock:
    box = NormalizedBox(0.0, top, 1.0, top + 0.1)
    return DocumentBlock(f"block_{int(top * 100)}", BlockKind.PARAGRAPH, 1, box, text)


def parsed(*blocks: DocumentBlock) -> ParsedDocument:
    return ParsedDocument("parser", (PageFrame(1, 100, 100),), blocks)


def field(name: str, text: str, top: float = 0.0) -> dict[str, Any]:
    box = [0.1, top + 0.02, 0.4, top + 0.08]
    return {"name": name, "text": text, "boxes": [{"page": 1, "box": box}]}


def cell_box(row: int, column: int) -> NormalizedBox:
    return NormalizedBox(column / 4, 0.5 + row / 10, (column + 1) / 4, 0.6 + row / 10)


def table(rows: list[list[str]]) -> DocumentBlock:
    cells = tuple(
        TableCell(r, c, text, cell_box(r, c), is_header=r == 0)
        for r, row in enumerate(rows)
        for c, text in enumerate(row)
    )
    return DocumentBlock("table_1", BlockKind.TABLE, 1, NormalizedBox(0, 0.5, 1, 1), "t", cells)


def cell_truth(rows: list[list[str]]) -> list[dict[str, Any]]:
    return [
        {
            "row": r,
            "column": c,
            "text": text,
            "header": r == 0,
            "page": 1,
            "box": list(cell_box(r, c).as_tuple()),
        }
        for r, row in enumerate(rows)
        for c, text in enumerate(row)
    ]


ROWS = [
    ["Test", "Result", "Unit", "Day"],
    ["Glucose", "74.51", "mg/dL", "16 11 2025"],
    ["Calcium", "9.56", "mg/dL", "16 11 2025"],
]


def one_field(metrics: ModuleType, expected: str, text: str) -> Any:
    truth = {"fields": [field("date", expected)], "cells": []}
    (reading,) = metrics.score_document(truth, parsed(paragraph(text))).fields
    return reading


@pytest.mark.parametrize(
    ("text", "outcome", "exact", "without_spaces"),
    [
        ("Signed on 08 09 1963 here", "right", True, True),
        ("Signed on 08 091963 here", "wrong", False, True),  # a real reading of the scan
        ("Signed on 08 09 1968 here", "wrong", False, False),
        ("Signed on 08 09 19635 here", "wrong", False, True),
        ("nothing of the kind", "lost", False, False),
    ],
)
def test_a_field_is_right_wrong_or_lost(
    metrics: ModuleType, text: str, outcome: str, exact: bool, without_spaces: bool
) -> None:
    reading = one_field(metrics, "08 09 1963", text)
    assert (reading.outcome, reading.exact) == (outcome, exact)
    assert reading.without_spaces is without_spaces


def test_case_is_forgiven_only_by_the_normalized_score(metrics: ModuleType) -> None:
    reading = one_field(metrics, "Dr. Ana Quill", "seen by DR. ANA  QUILL.")
    assert (reading.outcome, reading.exact) == ("right", False)


def test_a_value_somewhere_else_on_the_page_does_not_count(metrics: ModuleType) -> None:
    truth = {"fields": [field("date", "08 09 1963", top=0.0)], "cells": []}
    page = parsed(paragraph("other words"), paragraph("08 09 1963", top=0.3))
    (reading,) = metrics.score_document(truth, page).fields
    assert reading.outcome == "lost"


def test_a_value_over_two_lines_is_joined(metrics: ModuleType) -> None:
    truth = field("patient", "Ana Quill")
    truth["boxes"].append({"page": 1, "box": [0.1, 0.32, 0.4, 0.38]})
    page = parsed(paragraph("Name Ana"), paragraph("Quill born", top=0.3))
    (reading,) = metrics.score_document({"fields": [truth], "cells": []}, page).fields
    assert reading.outcome == "right"


def test_macro_f1_by_hand(metrics: ModuleType) -> None:
    """date: 1 right, 1 wrong, 1 lost gives 2*1/(2+3)=0.4. name: 1 of 1 gives 1. Mean 0.7."""
    truth = {
        "fields": [
            field("date", "2026-01-01", 0.0),
            field("date", "2026-01-02", 0.1),
            field("date", "2026-01-03", 0.2),
            field("name", "Ana Quill", 0.3),
        ],
        "cells": [],
    }
    page = parsed(
        paragraph("2026-01-01", 0.0), paragraph("2026-01-07", 0.1), paragraph("Ana Quill", 0.3)
    )
    scores = metrics.field_f1(metrics.score_document(truth, page).fields)
    assert (scores["date"].right, scores["date"].found, scores["date"].expected) == (1, 2, 3)
    assert scores["date"].value == pytest.approx(0.4)
    assert metrics.macro_f1(scores) == pytest.approx(0.7)


def test_cells_and_units_by_hand(metrics: ModuleType) -> None:
    """One wrong unit in 12 cells: 11 right, and 1 of the 2 values keeps its unit."""
    read = [ROWS[0], ["Glucose", "74.51", "7p/6", "16 11 2025"], ROWS[2]]
    truth = {"fields": [], "cells": cell_truth(ROWS)}
    score = metrics.score_document(truth, parsed(table(read)))
    f1 = metrics.cell_f1([score])
    assert (f1.right, f1.found, f1.expected) == (11, 12, 12)
    assert f1.value == pytest.approx(22 / 24)
    pairs = metrics.value_unit_pairs([score])
    assert (pairs.right, pairs.total) == (1, 2)


def test_an_empty_cell_is_lost_and_not_found(metrics: ModuleType) -> None:
    read = [ROWS[0], ["Glucose", "", "mg/dL", "16 11 2025"], ROWS[2]]
    score = metrics.score_document({"fields": [], "cells": cell_truth(ROWS)}, parsed(table(read)))
    f1 = metrics.cell_f1([score])
    assert (f1.right, f1.found, f1.expected) == (11, 11, 12)
    assert sum(cell.outcome == "lost" for cell in score.cells) == 1


def test_an_invented_cell_costs_precision(metrics: ModuleType) -> None:
    score = metrics.score_document({"fields": [], "cells": []}, parsed(table(ROWS)))
    f1 = metrics.cell_f1([score])
    assert (f1.right, f1.found, f1.expected, f1.value) == (0, 12, 0, 0)


def test_a_unit_that_moved_to_another_row_is_not_a_pair(metrics: ModuleType) -> None:
    block = table(ROWS)
    moved = tuple(
        TableCell(9, c.column, c.text, c.box) if (c.row, c.column) == (1, 2) else c
        for c in block.cells
    )
    block = DocumentBlock(block.block_id, block.kind, 1, block.box, "t", moved)
    score = metrics.score_document({"fields": [], "cells": cell_truth(ROWS)}, parsed(block))
    pairs = metrics.value_unit_pairs([score])
    assert (pairs.right, pairs.total) == (1, 2)


def test_a_file_that_failed_loses_everything(metrics: ModuleType) -> None:
    truth = {"fields": [field("date", "2026-01-01")], "cells": cell_truth(ROWS)}
    score = metrics.score_document(truth, None)
    assert [f.outcome for f in score.fields] == ["lost"]
    assert metrics.cell_f1([score]).value == 0
    assert metrics.macro_f1(metrics.field_f1(score.fields)) == 0


def test_nothing_to_measure_is_not_zero(metrics: ModuleType) -> None:
    assert metrics.macro_f1({}) is None
    assert metrics.Share(0, 0).value is None
    assert metrics.F1(0, 0, 0).value is None


@pytest.mark.parametrize(("name", "birth_date"), [("h2_digital", "right"), ("h2_scan", "wrong")])
def test_a_real_answer_of_the_parser(
    metrics: ModuleType, report: ModuleType, name: str, birth_date: str
) -> None:
    """The scan lost one space in the date of birth, and kept every cell."""
    rendition = {"h2_digital": "r1", "h2_scan": "r2"}[name]
    path = ROOT / "tests/fixtures/parser" / f"{name}.json"
    output = json.loads(path.read_text("utf-8"))["output"]
    (truth,) = [
        t
        for t in report.load_truth("train")
        if t["path"].endswith(f"labdoc_syn_02.v1.{rendition}.pdf")
    ]
    score = metrics.score_document(truth, parse_output(json.dumps(output).encode()))
    assert {f.name: str(f.outcome) for f in score.fields} == {
        "patient": "right",
        "birth_date": birth_date,
    }
    assert metrics.cell_f1([score]).value == 1
    pairs = metrics.value_unit_pairs([score])
    assert (pairs.right, pairs.total) == (4, 4)


def test_the_test_split_is_closed(report: ModuleType) -> None:
    with pytest.raises(ValueError, match="closed"):
        report.load_truth("test")


def write_run(report: ModuleType, folder: Path, split: str, engine: str) -> Path:
    """A run where no file has any text, to check the report and not the parser."""
    header = {
        "split": split,
        "engine": engine,
        "image": "sha256:0",
        "commit": "0",
        "github_run": "0",
        "cpus": 4,
        "only_scans": engine == "easyocr",
    }
    lines = [header]
    for truth in report.load_truth(split):
        if header["only_scans"] and truth["rendition"] == "digital":
            continue
        content = (report.FIXTURES / truth["path"]).read_bytes()
        lines.append(
            {
                "path": truth["path"],
                "sha256": hashlib.sha256(content).hexdigest(),
                "seconds": 1.0,
                "peak_memory_bytes": None,
                "error": "parser_timeout",
            }
        )
    path = folder / f"{split}.{engine}.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return path


def test_a_missed_target_is_reported_as_missed(report: ModuleType, tmp_path: Path) -> None:
    write_run(report, tmp_path, "confirmation", "rapidocr")
    text = report.render_report(report.score_all(tmp_path), "Notes.")
    assert "**MISSED**, with 0.000" in text
    assert "not present (" not in text and "not measured" in text


def test_a_tie_keeps_the_engine_in_use(report: ModuleType, tmp_path: Path) -> None:
    write_run(report, tmp_path, "selection", "rapidocr")
    assert report.ocr_choice(report.score_all(tmp_path)) is None
    write_run(report, tmp_path, "selection", "easyocr")
    choice = report.ocr_choice(report.score_all(tmp_path))
    assert choice["chosen"] == "rapidocr"
    totals = {name: count["total"] for name, count in choice["counts"].items()}
    assert totals == {"rapidocr": 53, "easyocr": 53}  # 13 fields and 40 cells in 4 scans


def test_a_run_with_a_missing_file_is_refused(report: ModuleType, tmp_path: Path) -> None:
    path = write_run(report, tmp_path, "confirmation", "rapidocr")
    lines = path.read_text("utf-8").splitlines()
    path.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="every file"):
        report.score_all(tmp_path)


def test_a_file_that_changed_after_the_run_is_refused(report: ModuleType, tmp_path: Path) -> None:
    path = write_run(report, tmp_path, "confirmation", "rapidocr")
    header, first, *others = path.read_text("utf-8").splitlines()
    changed = json.dumps({**json.loads(first), "sha256": "0" * 64})
    path.write_text("\n".join([header, changed, *others]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed after the run"):
        report.score_all(tmp_path)


def test_a_value_on_another_page_does_not_count(metrics: ModuleType) -> None:
    truth = field("date", "08 09 1963")
    truth["boxes"][0]["page"] = 2
    page = parsed(paragraph("08 09 1963"))
    (reading,) = metrics.score_document({"fields": [truth], "cells": []}, page).fields
    assert reading.outcome == "lost"


def test_the_committed_report_comes_from_the_committed_answers(report: ModuleType) -> None:
    results = report.score_all(report.REPORTS / "answers")
    notes = (report.REPORTS / "notes.md").read_text("utf-8")
    committed = (report.REPORTS / "extraction-report.md").read_text("utf-8")
    assert report.render_report(results, notes) == committed
