"""The LOINC license requires its notice word for word in every copy."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# Section 10 of https://loinc.org/license, last updated August 6, 2026, consulted on 2026-12-28.
LOINC_NOTICE = (
    "This material contains content from LOINC (http://loinc.org). LOINC is copyright © "
    "Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) "
    "Committee and is available at no cost under the license at http://loinc.org/license. "
    "LOINC® is a registered United States trademark of Regenstrief Institute, Inc."
)


@pytest.mark.unit
@pytest.mark.parametrize(
    "path",
    ["NOTICE.md", "README.md", "docs/data/sources-and-rights.md", "data/synthea/README.md"],
)
def test_document_quotes_the_official_notice(path: str) -> None:
    lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
    quoted = [x.removeprefix("> ") for x in lines if "This material contains content from" in x]
    assert quoted == [LOINC_NOTICE]


@pytest.mark.unit
@pytest.mark.parametrize("path", ["data/sources.json", "data/manifest.json"])
def test_data_registry_carries_the_official_notice(path: str) -> None:
    sources = json.loads((ROOT / path).read_text(encoding="utf-8"))["sources"]
    assert [s["notice"] for s in sources if s["source_id"] == "loinc"] == [LOINC_NOTICE]
