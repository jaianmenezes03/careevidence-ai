"""Labels enter the evaluation package through one door, which refuses the held-out split."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

import careevidence.evaluation

PACKAGE = Path(careevidence.evaluation.__file__).parent
DOOR = "cases.py"
# Modules of the dataset build that hold no label. Any other one, such as the oracle, the truth of
# the documents or the bench, needs a reason to be here.
WITHOUT_LABELS = frozenset(
    {
        "careevidence.ingestion.corpus",
        "careevidence.ingestion.leakage",
        "careevidence.ingestion.policies",
    }
)
LABEL_FOLDERS = frozenset({"oracle", "truth"})


def label_access(source: str) -> Iterator[str]:
    """Give each import of a module that can read labels, and each path that names them."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            is_package = module in ("careevidence", "careevidence.ingestion")
            names = [f"{module}.{a.name}" for a in node.names] if is_package else [module]
        else:
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                parts = set(node.value.replace("\\", "/").split("/"))
                if parts & LABEL_FOLDERS:
                    yield node.value
            continue
        for name in names:
            if name.startswith("careevidence.ingestion") and name not in WITHOUT_LABELS:
                yield name


def test_only_the_split_reader_can_reach_labels() -> None:
    found = {
        path.relative_to(PACKAGE).as_posix(): sorted(label_access(path.read_text(encoding="utf-8")))
        for path in PACKAGE.rglob("*.py")
    }
    assert {name: access for name, access in found.items() if access} == {
        DOOR: ["careevidence.ingestion.oracle", "oracle"]
    }


@pytest.mark.parametrize(
    "source",
    [
        "from careevidence.ingestion.oracle import load_oracle",
        "from careevidence.ingestion import oracle",
        "from careevidence import ingestion",
        "import careevidence.ingestion.oracle as reader",
        "def late():\n    from careevidence.ingestion.bench.artifact import read",
        "path = root / 'oracle' / 'test.jsonl'",
        "path = 'data/fixtures/h2/truth/test.json'",
    ],
)
def test_each_way_around_the_reader_is_noticed(source: str) -> None:
    assert list(label_access(source))


def test_the_corpus_and_the_policies_are_not_labels() -> None:
    source = "from careevidence.ingestion.corpus import load_corpus\nname = 'An oracle file.'"
    assert not list(label_access(source))
