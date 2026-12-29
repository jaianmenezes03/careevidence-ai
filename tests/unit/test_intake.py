"""Intake checks, and the PDF inspection that runs inside the sandbox."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from careevidence.domain.documents import DocumentVersion
from careevidence.domain.errors import QuarantineError, QuarantineReason, ValidationError
from careevidence.ingestion import intake, pdf_inspection
from careevidence.ingestion.intake import IntakePolicy, check_intake
from careevidence.ingestion.pdf_inspection import inspect_pdf
from careevidence.ingestion.raw_pdf import build_pdf, stream
from careevidence.ingestion.sandbox import SandboxLimits

DOCUMENTS = Path("data/fixtures/h2/documents")
SOURCE = "h2_fixture"
POLICY = IntakePolicy(approved_sources=frozenset({SOURCE}))
PAGE = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 420 595] >>"


def make_version(content: bytes, media_type: str = "application/pdf") -> DocumentVersion:
    return DocumentVersion(
        tenant_id="tenant_alpha",
        patient_id="patient_syn_01",
        document_id="doc_1",
        version_id="v1",
        content_sha256=hashlib.sha256(content).hexdigest(),
        media_type=media_type,
        size_bytes=len(content),
        recorded_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def pdf(*extra: bytes, catalog: bytes = b"", page: bytes = PAGE, kids: int = 1) -> bytes:
    """A small PDF. The extra objects are numbered from 4 and no page has to use them."""
    return build_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R %s >>" % catalog,
            b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b"3 0 R " * kids, kids),
            page,
            *extra,
        ]
    )


def refusal(content: bytes) -> QuarantineReason:
    with pytest.raises(QuarantineError) as caught:
        inspect_pdf(content)
    return caught.value.reason


def test_every_committed_document_passes_the_inspection() -> None:
    documents = sorted(DOCUMENTS.rglob("*.pdf"))
    assert documents
    assert all(inspect_pdf(path.read_bytes()) >= 1 for path in documents)


def test_an_acceptable_document_returns_its_page_count() -> None:
    content = next(iter(sorted(DOCUMENTS.rglob("*.pdf")))).read_bytes()
    assert check_intake(content, make_version(content), SOURCE, POLICY) == 1


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (pdf(b"<< /S /JavaScript >>"), "script"),
        (pdf(b"<< /S /Java#53cript >>"), "script"),
        (pdf(b"<< /S 5 0 R >>", b"/JavaScript"), "script"),
        (pdf(b"<< /J#53 (x) >>"), "script"),
        (pdf(b"[[<< /A << /JS (x) >> >>]]"), "script"),
        (pdf(catalog=b"/AcroForm << /XFA (x) >>"), "script"),
        (pdf(b"<< /S /Launch /F (a) >>"), "external_action"),
        (pdf(b"<< /S /SubmitForm >>"), "external_action"),
        (pdf(b"<< /S /GoToR >>"), "external_action"),
        (pdf(b"<< /Subtype /FileAttachment >>"), "embedded_file"),
        (pdf(b"<< /Subtype /RichMedia >>"), "embedded_file"),
        (pdf(b"<< /EF << >> >>"), "embedded_file"),
        (pdf(stream(b"x", b"/Type /EmbeddedFile")), "embedded_file"),
        (pdf(stream(b"x", b"/Filter /JBIG2Decode")), "unsupported_filter"),
        (pdf(stream(b"x", b"/Filter [/DCTDecode /FlateDecode]")), "unsupported_filter"),
        (pdf(stream(b"x", b"/F (other.bin)")), "unsupported_filter"),
        (
            pdf(stream(b"x", b"/Subtype /Image /Width 100000 /Height 100000 /Filter /DCTDecode")),
            "decoded_size",
        ),
        (pdf(page=PAGE.replace(b"420", b"0")), "page_size"),
        (pdf(page=PAGE.replace(b">>", b"/UserUnit 10 >>")), "page_size"),
        (pdf(kids=0), "malformed"),
        (b"%PDF-1.7\n%%EOF\n", "malformed"),
        (pdf(b"[" * 5000 + b"]" * 5000), "malformed"),
    ],
)
def test_forbidden_content_is_found_anywhere_in_the_file(content: bytes, reason: str) -> None:
    assert refusal(content) == reason


def test_page_limit_is_inclusive() -> None:
    assert inspect_pdf(pdf(kids=pdf_inspection.MAX_PAGES)) == pdf_inspection.MAX_PAGES
    assert refusal(pdf(kids=pdf_inspection.MAX_PAGES + 1)) == "too_many_pages"


def test_decoded_size_counts_all_streams_together(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_inspection, "MAX_DECODED_BYTES", 1000)
    part = stream(zlib.compress(bytes(600)), b"/Filter /FlateDecode")
    assert inspect_pdf(pdf(part)) == 1
    assert refusal(pdf(part, part)) == "decoded_size"


def test_checks_before_the_file_is_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_: object) -> bytes:
        raise AssertionError("The file was opened.")

    monkeypatch.setattr(intake, "run_sandboxed", never)
    good = pdf()
    buffer = io.BytesIO(good)
    with zipfile.ZipFile(buffer, "a") as archive:
        archive.writestr("note.txt", "synthetic")
    polyglot = buffer.getvalue()
    assert polyglot.startswith(b"%PDF-")

    small = IntakePolicy(approved_sources=POLICY.approved_sources, max_bytes=len(good) - 1)
    nobody = IntakePolicy(approved_sources=frozenset())
    same_size = good[:-2] + b"x\n"
    cases = [
        (good, make_version(good), "elsewhere", POLICY, "unapproved_source"),
        (good, make_version(good), SOURCE, nobody, "unapproved_source"),
        (good, make_version(good), SOURCE, small, "too_large"),
        (same_size, make_version(good), SOURCE, POLICY, "content_mismatch"),
        (good, make_version(good, "text/plain"), SOURCE, POLICY, "unsupported_type"),
        (b"\n" + good, make_version(b"\n" + good), SOURCE, POLICY, "unsupported_type"),
        (polyglot, make_version(polyglot), SOURCE, POLICY, "archive"),
        (b"\x1f\x8b" + good, make_version(b"\x1f\x8b" + good), SOURCE, POLICY, "archive"),
    ]
    for content, version, source, policy, reason in cases:
        with pytest.raises(QuarantineError) as caught:
            check_intake(content, version, source, policy)
        assert caught.value.reason == reason


@pytest.mark.parametrize(
    "output",
    [
        b"",
        b"not json",
        b"[]",
        b"{}",
        b'{"page_count": 0}',
        b'{"page_count": true}',
        b'{"page_count": "1"}',
        b'{"reason": "made up"}',
    ],
)
def test_an_unexpected_verdict_is_never_an_approval(
    output: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(intake, "run_sandboxed", lambda *_: output)
    content = pdf()
    with pytest.raises(QuarantineError) as caught:
        check_intake(content, make_version(content), SOURCE, POLICY)
    assert caught.value.reason is QuarantineReason.PARSER_CRASHED


@pytest.mark.parametrize(
    ("content", "verdict"),
    [(pdf(), {"page_count": 1}), (pdf(b"<< /JS (x) >>"), {"reason": "script"})],
)
def test_the_child_writes_its_verdict_as_json(
    content: bytes,
    verdict: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(content)))
    pdf_inspection.main()
    assert json.loads(capsys.readouterr().out) == verdict


def test_limits_must_be_positive() -> None:
    for limits in ((0, 1, None), (1, 0, None), (1, 1, 0)):
        with pytest.raises(ValidationError):
            SandboxLimits(*limits)
    with pytest.raises(ValidationError):
        IntakePolicy(approved_sources=frozenset(), max_bytes=0)
