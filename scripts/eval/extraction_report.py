"""Run the real parser over one split, and write the extraction report of H2 from its answers.

``run`` needs Docker, the parser image and its models. It writes ``reports/h2/answers``, one line
for each file. ``score`` reads only those lines and the truth, so anybody can compute the numbers
again without the parser. The ``test`` split is not an option: it stays closed for H6 (ADR-013).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from extraction_metrics import (
    F1,
    Outcome,
    PageScore,
    Share,
    cell_f1,
    field_f1,
    macro_f1,
    score_document,
    value_unit_pairs,
)

from careevidence.adapters.parsing import ParserContainer
from careevidence.adapters.parsing.output import parse_output
from careevidence.domain.errors import QuarantineError

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "data" / "fixtures" / "h2"
REPORTS = ROOT / "reports" / "h2"
SPLITS = ("train", "selection", "confirmation")
SLICES = ("digital", "clean_scan", "poor_scan")
CONTROLLED = SLICES[:2]  # The target covers clean pages and clean scans together.
TARGET = 0.90
POLL_SECONDS = 0.2


@dataclass(frozen=True, slots=True)
class Engine:
    name: str
    image: str
    models: Path


ENGINES = {
    "rapidocr": Engine("rapidocr", "careevidence-parser:local", ROOT / ".local" / "parser-models"),
    "easyocr": Engine(
        "easyocr",
        "careevidence-parser-easyocr:local",
        ROOT / ".local" / "parser-models-easyocr",
    ),
}


# Running the parser


class PeakMemory(threading.Thread):
    """Read the highest memory of the parser container while it runs.

    The kernel of the host counts it, also the pages of the model files. The count goes away with
    the container, so the last value seen is kept. Where the host does not show it, there is no
    number, and none is invented.
    """

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self._over = threading.Event()
        self.peak: int | None = None

    def run(self) -> None:
        counter: Path | None = None
        while not self._over.wait(POLL_SECONDS):
            if counter is None:
                names = "name=careevidence-parser-"
                found = _docker("ps", "--quiet", "--no-trunc", "--filter", names).split()
                if len(found) == 1:
                    scope = f"system.slice/docker-{found[0]}.scope/memory.peak"
                    counter = Path("/sys/fs/cgroup") / scope
                continue
            try:
                self.peak = max(self.peak or 0, int(counter.read_text()))
            except OSError:
                continue

    def finish(self) -> int | None:
        self._over.set()
        self.join()
        return self.peak


def _docker(*arguments: str) -> str:
    return subprocess.run(
        ["docker", *arguments],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def load_truth(split: str) -> list[dict[str, Any]]:
    if split not in SPLITS:
        raise ValueError("This split is closed.")
    lines = (FIXTURES / "truth" / f"{split}.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines]


def run(split: str, engine: Engine, directory: Path, *, only_scans: bool) -> Path:
    """Parse every file of a split, one container for each, as the application does."""
    target = directory / f"{split}.{engine.name}.jsonl"
    if target.exists():
        raise SystemExit(f"{target.name} exists. A split is measured once.")
    image = _docker("image", "inspect", "--format", "{{.Id}}", engine.image)
    container = ParserContainer(image, engine.models)
    records: list[dict[str, Any]] = [
        {
            "split": split,
            "engine": engine.name,
            "image": image,
            "commit": os.environ.get("GITHUB_SHA"),
            "github_run": os.environ.get("GITHUB_RUN_ID"),
            "cpus": os.cpu_count(),
            "only_scans": only_scans,
        }
    ]
    for truth in load_truth(split):
        if only_scans and truth["rendition"] == "digital":
            continue
        records.append(_parse(truth["path"], container))
        print(truth["path"], records[-1]["seconds"], records[-1].get("error", "ok"), flush=True)
    directory.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(record, ensure_ascii=False, separators=(",", ":")) for record in records]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return target


def _parse(path: str, container: ParserContainer) -> dict[str, Any]:
    content = (FIXTURES / path).read_bytes()
    memory = PeakMemory()
    memory.start()
    start = time.monotonic()
    answer: dict[str, Any]
    try:
        answer = {"output": json.loads(container.run(content))}
    except QuarantineError as error:  # an outage stops the run, because it is not a result
        answer = {"error": error.reason.value}
    seconds = time.monotonic() - start
    return {
        "path": path,
        "sha256": hashlib.sha256(content).hexdigest(),
        "seconds": round(seconds, 2),
        "peak_memory_bytes": memory.finish(),
        **answer,
    }


# Scoring the answers


@dataclass(frozen=True, slots=True)
class Scored:
    path: str
    rendition: str
    pages: int
    seconds: float
    peak_memory_bytes: int | None
    failed: bool
    score: PageScore


def load_answers(path: Path) -> tuple[dict[str, Any], list[Scored]]:
    """Read one run and score it. Every file of the split must be there, unchanged."""
    header, *records = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    truths = {truth["path"]: truth for truth in load_truth(header["split"])}
    if header["only_scans"]:
        truths = {p: truth for p, truth in truths.items() if truth["rendition"] != "digital"}
    if [record["path"] for record in records] != list(truths):
        raise ValueError(f"{path.name} does not have every file of its split.")
    scored = []
    for record in records:
        content = (FIXTURES / record["path"]).read_bytes()
        if hashlib.sha256(content).hexdigest() != record["sha256"]:
            raise ValueError(f"{record['path']} changed after the run.")
        truth = truths[record["path"]]
        failed = "error" in record
        parsed = None if failed else parse_output(json.dumps(record["output"]).encode())
        scored.append(
            Scored(
                record["path"],
                truth["rendition"],
                truth["pages"],
                record["seconds"],
                record["peak_memory_bytes"],
                failed,
                score_document(truth, parsed),
            )
        )
    return header, scored


def summarize(files: Sequence[Scored]) -> dict[str, Any]:
    """Every number comes with what it was counted over."""
    scores = [file.score for file in files]
    fields = [field for score in scores for field in score.fields]
    by_name = field_f1(fields)
    cells = [cell for score in scores for cell in score.cells]
    memory = [file.peak_memory_bytes for file in files if file.peak_memory_bytes is not None]
    return {
        "files": len(files),
        "pages": sum(file.pages for file in files),
        "failed_files": sum(file.failed for file in files),
        "field_macro_f1": _rounded(macro_f1(by_name)),
        "fields": {name: _f1(score) for name, score in by_name.items()},
        "fields_right": _share(Share(sum(f.outcome is Outcome.RIGHT for f in fields), len(fields))),
        "fields_exact": _share(Share(sum(f.exact for f in fields), len(fields))),
        "fields_right_without_spaces": _share(
            Share(sum(f.without_spaces for f in fields), len(fields))
        ),
        "fields_lost": sum(f.outcome is Outcome.LOST for f in fields),
        "cells": _f1(cell_f1(scores)),
        "cells_right": _share(Share(sum(c.outcome is Outcome.RIGHT for c in cells), len(cells))),
        "value_unit_pairs": _share(value_unit_pairs(scores)),
        "seconds_median": round(statistics.median(file.seconds for file in files), 1),
        "seconds_max": round(max(file.seconds for file in files), 1),
        "peak_memory_mb_max": round(max(memory) / 1_000_000) if memory else None,
        "files_with_memory": len(memory),
    }


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _f1(score: F1) -> dict[str, Any]:
    return {
        "f1": _rounded(score.value),
        "right": score.right,
        "found": score.found,
        "expected": score.expected,
    }


def _share(share: Share) -> dict[str, Any]:
    return {"share": _rounded(share.value), "right": share.right, "total": share.total}


def errors_of(files: Iterable[Scored]) -> list[dict[str, Any]]:
    """List every field and cell that is not right, so nothing hides in a mean."""
    found = []
    for file in files:
        found += [
            {"path": file.path, "item": f.name, "expected": f.expected, "read": f.read}
            for f in file.score.fields
            if f.outcome is not Outcome.RIGHT
        ]
        found += [
            {
                "path": file.path,
                "item": f"cell p{c.page} r{c.row} c{c.column}",
                "expected": c.expected,
                "read": c.read,
            }
            for c in file.score.cells
            if c.outcome is not Outcome.RIGHT
        ]
    return found


def score_all(directory: Path) -> list[dict[str, Any]]:
    """Score every run, in a fixed order, with its slices apart."""
    order = {split: index for index, split in enumerate(SPLITS)}
    runs = [load_answers(path) for path in directory.glob("*.jsonl")]
    # RapidOCR is the engine in use, so it comes before the one it is compared with.
    runs.sort(key=lambda item: (order[item[0]["split"]], item[0]["engine"] != "rapidocr"))
    results = []
    for header, files in runs:
        slices = {
            name: summarize(held)
            for name in SLICES
            if (held := [file for file in files if file.rendition == name])
        }
        controlled = [file for file in files if file.rendition in CONTROLLED]
        results.append(
            {
                **header,
                "controlled": summarize(controlled),
                "slices": slices,
                "errors": errors_of(files),
            }
        )
    return results


def ocr_choice(results: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """Apply the rule of ADR-025: the most right items on the scans of ``selection``.

    A tie keeps RapidOCR.
    """
    counts = {}
    for result in results:
        if result["split"] == "selection":
            scans = [result["slices"][name] for name in SLICES[1:]]
            shares = [s[key] for s in scans for key in ("fields_right", "cells_right")]
            counts[result["engine"]] = {
                "right": sum(share["right"] for share in shares),
                "total": sum(share["total"] for share in shares),
            }
    if counts.keys() != ENGINES.keys():
        return None
    better = counts["easyocr"]["right"] > counts["rapidocr"]["right"]
    return {"counts": counts, "chosen": "easyocr" if better else "rapidocr"}


# Writing the report


def _cell_text(share: dict[str, Any]) -> str:
    if share["share"] is None:
        return "not present"
    return f"{share['share']:.3f} ({share['right']}/{share['total']})"


def _number(value: float | None) -> str:
    return "not measured" if value is None else f"{value:.3f}"


def _table(result: dict[str, Any]) -> list[str]:
    lines = [
        "| Slice | Files | Failed | Field macro F1 | Fields right | Right without spaces"
        " | Cells right | Value with unit | Seconds, median and max | Peak memory |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, summary in {"clean + scan": result["controlled"], **result["slices"]}.items():
        memory = summary["peak_memory_mb_max"]
        lines.append(
            f"| {name} | {summary['files']} | {summary['failed_files']} "
            f"| {_number(summary['field_macro_f1'])} | {_cell_text(summary['fields_right'])} "
            f"| {_cell_text(summary['fields_right_without_spaces'])} "
            f"| {_cell_text(summary['cells_right'])} | {_cell_text(summary['value_unit_pairs'])} "
            f"| {summary['seconds_median']} and {summary['seconds_max']} "
            f"| {'not measured' if memory is None else f'{memory} MB'} |"
        )
    return lines


def render_report(results: Sequence[dict[str, Any]], notes: str) -> str:
    lines = [
        "# H2 Extraction Report",
        "",
        "Written by `poe extraction-report` from the answers in `answers/`. Do not edit it: the"
        " text comes from `notes.md`.",
        "",
        notes.strip(),
        "",
        "## Target",
        "",
    ]
    held = [r for r in results if r["split"] == "confirmation" and r["engine"] == "rapidocr"]
    if held:
        value = held[0]["controlled"]["field_macro_f1"]
        verdict = "reached" if value >= TARGET else "MISSED"
        lines.append(
            f"Provisional G-EXTRACTION, macro F1 of at least {TARGET:.2f} on clean pages and clean"
            f" scans of `confirmation`: **{verdict}**, with {value:.3f}."
        )
    else:
        lines.append("Not measured yet: `confirmation` did not run.")
    if choice := ocr_choice(results):
        counts = ", ".join(
            f"{name} {c['right']} of {c['total']}" for name, c in choice["counts"].items()
        )
        lines += [
            "",
            f"OCR engine chosen on the scans of `selection`: **{choice['chosen']}**. Right fields"
            f" and cells: {counts}.",
        ]
    for result in results:
        lines += [
            "",
            f"## `{result['split']}` with {result['engine']}",
            "",
            f"GitHub run {result['github_run']}, commit `{str(result['commit'])[:12]}`,"
            f" image `{result['image'][:19]}`, {result['cpus']} CPUs.",
            "",
            *_table(result),
            "",
            f"Not right: {len(result['errors'])}. `null` means that nothing close was there.",
            "",
        ]
        lines += [
            f"- `{Path(e['path']).stem}`, {e['item']}: {json.dumps(e['expected'])} read as"
            f" {json.dumps(e['read'])}"
            for e in result["errors"]
        ]
    return "\n".join(lines).rstrip() + "\n"


def write_report(directory: Path = REPORTS) -> None:
    results = score_all(directory / "answers")
    payload = {"target": TARGET, "ocr_choice": ocr_choice(results), "runs": results}
    text = json.dumps(payload, indent=1, ensure_ascii=False) + "\n"
    (directory / "extraction-results.json").write_text(text, encoding="utf-8", newline="\n")
    notes = (directory / "notes.md").read_text("utf-8")
    report = render_report(results, notes)
    (directory / "extraction-report.md").write_text(report, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("score", help="Write the report from the committed answers.")
    runner = commands.add_parser("run", help="Run the real parser over one split.")
    runner.add_argument("--split", choices=SPLITS, required=True)
    runner.add_argument("--engine", choices=ENGINES, default="rapidocr")
    runner.add_argument("--only-scans", action="store_true")
    arguments = parser.parse_args()
    if arguments.command == "score":
        write_report()
        return
    engine = ENGINES[arguments.engine]
    target = run(arguments.split, engine, REPORTS / "answers", only_scans=arguments.only_scans)
    print(f"written: {target}")


if __name__ == "__main__":
    main()
