"""Labels must not reach the rendered documents through any channel."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.document_set import require_no_document_leakage
from careevidence.ingestion.oracle import load_oracle
from careevidence.ingestion.raw_pdf import build_pdf, stream
from careevidence.ingestion.render import render_text

pytestmark = pytest.mark.security

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"
NAME = "documents/tenant_alpha/patient_syn_01/doc_syn_001_01.v1.r1.pdf"


@pytest.fixture(scope="module")
def cases() -> tuple[OracleCase, ...]:
    return load_oracle(FIXTURES / "h1" / "oracle")


def _audit(files: dict[str, bytes], cases: tuple[OracleCase, ...]) -> float:
    return require_no_document_leakage(files, cases, {c.patient_id: c.split for c in cases})


def test_committed_documents_have_no_leakage(cases: tuple[OracleCase, ...]) -> None:
    root = FIXTURES / "h2"
    files = {
        p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "documents").rglob("*.pdf")
    }
    assert len(files) == 91
    assert 0 < _audit(files, cases) < 0.5


def _with_metadata(value: str) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(render_text("Plain page", [])[0])))
    writer.add_metadata({"/Subject": value})
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_planted_labels_are_found_in_every_channel(cases: tuple[OracleCase, ...]) -> None:
    label = cases[0].expected[0].requirement_id
    clean = render_text("Plain page", [])[0]
    assert _audit({NAME: clean}, cases) == 0
    hidden = build_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 9 9] >>",
            stream(label.encode()),
        ]
    )
    planted = {
        "text": {NAME: render_text(f"Note {label} here", [])[0]},
        "metadata": {NAME: _with_metadata(label)},
        "metadata, encoded": {NAME: _with_metadata(f"\u017b {label}")},
        "name": {NAME.replace("doc_syn_001_01", cases[0].case_id): clean},
        "unused object": {NAME: hidden},
        "rendition name": {NAME.replace(".r1", ".poor_scan"): clean},
    }
    for channel, files in planted.items():
        with pytest.raises(ValidationError, match="Document leakage"):
            _audit(files, cases)
            pytest.fail(f"not found in {channel}")


def test_similar_tables_in_two_splits_are_refused(cases: tuple[OracleCase, ...]) -> None:
    by_split = {c.split: c for c in cases}
    train, test = by_split[DatasetSplit.TRAIN], by_split[DatasetSplit.TEST]
    content = render_text("Glucose in blood was measured by the bench today", [])[0]

    def table(case: OracleCase) -> str:
        return f"documents/{case.tenant_id}/{case.patient_id}/labdoc_x.v1.r1.pdf"

    with pytest.raises(ValidationError, match="similar"):
        _audit({table(train): content, table(test): content}, cases)
