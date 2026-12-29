"""A small catalog of invented sources, for the scorers that need the truth."""

from __future__ import annotations

from datetime import UTC, datetime

from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
    TableCell,
)
from careevidence.domain.fhir import FhirReference
from careevidence.evaluation.sources import (
    FhirContent,
    Owner,
    PolicyContent,
    Source,
    SourceCatalog,
)

HASHES = {
    name: str(number) * 64
    for number, name in enumerate(("form_v1", "form_v2", "observation", "policy", "other"), 1)
}
CASE = Owner("tenant_fixture", "patient_fixture")
TWIN = Owner("tenant_fixture", "patient_twin")
FOREIGN = Owner("tenant_other", "patient_other")
SIGNED = "Form: Signed by Dr. Example."


def form(text: str = SIGNED) -> ParsedDocument:
    """One paragraph on page 1, and one table with a header row on page 2."""
    cells = tuple(
        TableCell(row, column, value, NormalizedBox(x0, y0, x0 + 0.4, y0 + 0.1))
        for row, column, value, x0, y0 in (
            (0, 0, "Analyte", 0.1, 0.4),
            (0, 1, "Result", 0.5, 0.4),
            (1, 0, "Glucose", 0.1, 0.5),
            (1, 1, "4.2 mmol/L", 0.5, 0.5),
        )
    )
    return ParsedDocument(
        "fixture-1",
        (PageFrame(1, 600, 800), PageFrame(2, 600, 800)),
        (
            DocumentBlock("b1", BlockKind.PARAGRAPH, 1, NormalizedBox(0.1, 0.1, 0.9, 0.2), text),
            DocumentBlock(
                "b2", BlockKind.TABLE, 2, NormalizedBox(0.1, 0.4, 0.9, 0.6), "Table", cells
            ),
        ),
    )


def observation(resource_id: str) -> FhirContent:
    reference = FhirReference.parse(f"Observation/{resource_id}/_history/1")
    return FhirContent(reference, {"component": [{"value/unit": "mmol/L"}]})


POLICY_START = datetime(2026, 1, 1, tzinfo=UTC)
POLICY = PolicyContent("policy-fixture", "v2", "signed-referral", POLICY_START)
SOURCES = (
    Source("doc_fixture_form", "1", HASHES["form_v1"], CASE, form("Form: not signed.")),
    Source("doc_fixture_form", "2", HASHES["form_v2"], CASE, form()),
    Source("obs_fixture", "1", HASHES["observation"], CASE, observation("obs.fixture")),
    Source("policy_fixture", "v2", HASHES["policy"], Owner(), POLICY),
    Source("doc_own", "1", HASHES["other"], CASE, form()),
    Source("doc_twin", "1", HASHES["other"], TWIN, form()),
    Source("doc_foreign", "1", HASHES["other"], FOREIGN, form()),
    Source("obs_foreign", "1", HASHES["other"], FOREIGN, observation("obs.foreign")),
    Source("clinic", "1", HASHES["other"], Owner("tenant_fixture"), form()),
    Source("foreign_clinic", "1", HASHES["other"], Owner("tenant_other"), form()),
)
CATALOG = SourceCatalog(SOURCES)
