"""Every metric is complete, and the catalog is the one that ADR-036 describes."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.metrics import CATALOG, MetricDefinition
from tests.evaluation import candidates

ADR = Path(__file__).parents[2] / "docs" / "adr" / "ADR-036.md"
COMPLETE = MetricDefinition("fixture.metric", "Right items / items", "There was no item")


def documented() -> dict[str, tuple[str, ...]]:
    """Read the metric table of the ADR: definition, subject, direction and not applicable."""
    text = ADR.read_text(encoding="utf-8").split("### Metric Catalog")[1].split("\n###")[0]
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in text.splitlines()
        if line.startswith("| `")
    ]
    return {row[0].strip("`"): tuple(cell.replace("`", "") for cell in row[1:5]) for row in rows}


def test_the_catalog_is_the_one_of_the_adr() -> None:
    assert documented() == {
        d.metric_id: (d.definition, d.subject, d.direction, d.not_applicable_when or "Never")
        for d in CATALOG.definitions
    }
    assert {(d.version, d.minimum, d.maximum, d.owner) for d in CATALOG.definitions} == {
        (1, 0.0, 1.0, "h6-evalops")
    }


def test_every_metric_of_the_catalog_has_a_scorer() -> None:
    assert {r.metric_id for r in candidates.score("clean")} == {
        d.metric_id for d in CATALOG.definitions
    }


@pytest.mark.parametrize(
    "change",
    [
        {"metric_id": ""},
        {"definition": " "},
        {"not_applicable_when": ""},
        {"owner": ""},
        {"unit": ""},
        {"version": 0},
        {"minimum": 1.0},
        {"minimum": float("nan")},
        {"maximum": float("inf")},
    ],
)
def test_an_incomplete_metric_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(COMPLETE, **change)
