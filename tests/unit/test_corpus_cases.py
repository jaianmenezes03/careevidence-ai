"""The cases of the API come from the records, and agree with the oracle they never read."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.ingestion.cases import load_corpus_cases
from careevidence.ingestion.oracle import load_oracle

H1 = Path("data/fixtures/h1")

pytestmark = pytest.mark.unit


def test_the_cases_are_those_of_the_oracle() -> None:
    expected = {
        (c.case_id, c.tenant_id, c.patient_id, c.request_id, c.policy_id)
        for c in load_oracle(H1 / "oracle")
    }
    cases = load_corpus_cases(H1 / "fhir")
    assert len(cases) == len(expected) == 24
    assert {
        (c.case_id, c.tenant_id, c.patient_id, c.service_request_ref, c.policy_family)
        for c in cases
    } == expected
    assert [c.case_id for c in cases] == sorted(c.case_id for c in cases)


@pytest.mark.security
def test_the_cases_need_no_label(tmp_path: Path) -> None:
    """Only the records are copied, so reading a label or a split would fail."""
    shutil.copytree(H1 / "fhir", tmp_path / "fhir")
    cases = load_corpus_cases(tmp_path / "fhir")
    assert cases == load_corpus_cases(H1 / "fhir")
    text = json.dumps([asdict(case) for case in cases], default=str)
    for label in ("slice", "split", "gold", "style_", "PRESENT", "MISSING", "confirmation"):
        assert label not in text


def _corpus(tmp_path: Path, change: Callable[[dict[str, Any]], object]) -> Path:
    folder = tmp_path / "tenant_alpha"
    folder.mkdir()
    bundle = json.loads((H1 / "fhir/tenant_alpha/patient_syn_01.json").read_text("utf-8"))
    requests = [e for e in bundle["entry"] if e["resource"]["resourceType"] == "ServiceRequest"]
    change(requests[0]["resource"])
    (folder / "patient_syn_01.json").write_text(json.dumps(bundle), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["code"]["coding"][0].update(code="other"),
        lambda r: r["subject"].update(reference="Patient/patient.syn.02"),
        lambda r: r.update(id="req.syn.002"),
        lambda r: r.update(id="other.1"),
        lambda r: r.pop("authoredOn"),
        lambda r: r["code"]["coding"][0].update(display=" "),
        lambda r: r["code"]["coding"][0].pop("display"),
    ],
    ids=["service", "patient", "repeated", "id", "date", "blank title", "no title"],
)
def test_a_request_that_cannot_be_a_case_stops_the_start(tmp_path: Path, change: Any) -> None:
    with pytest.raises(ValidationError):
        load_corpus_cases(_corpus(tmp_path, change))


def test_a_missing_corpus_stops_the_start(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        load_corpus_cases(tmp_path)
