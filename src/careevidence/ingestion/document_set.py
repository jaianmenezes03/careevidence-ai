"""Build the H2 document set: PDFs, scans, hostile samples and their separate truth."""

from __future__ import annotations

import base64
import hashlib
import io
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import from_fhir_id
from careevidence.ingestion import fhir_builder as fhir
from careevidence.ingestion.corpus import CorpusBundle, Templates, load_corpus_inputs
from careevidence.ingestion.dataset import Dataset, build_dataset
from careevidence.ingestion.hostile import build_hostile_samples
from careevidence.ingestion.leakage import label_markers
from careevidence.ingestion.render import TableStyle, render_table, render_text
from careevidence.ingestion.render_truth import PageTruth, locate_fields, render_truth_line
from careevidence.ingestion.scan import CLEAN_SCAN, POOR_SCAN, ScanProfile, scan_pdf
from careevidence.ingestion.scenarios import template_family_of
from careevidence.ingestion.splits import NEAR_DUPLICATE_THRESHOLD, jaccard, shingles

MAX_SET_BYTES = 10 * 1024 * 1024
ROTATED_PATIENT = "patient_syn_06"
_REQUEST_FORMS = frozenset({fhir.REFERRAL_FORM_CODE, fhir.ORDER_FORM_CODE})
_TRUTH_WORDS = frozenset({"rendition", "poor_scan", "clean_scan", "hostile", "ground_truth"})

type Resource = dict[str, Any]


@dataclass(frozen=True, slots=True)
class _LabStyle:
    table: TableStyle
    patient_label: str
    birth_label: str
    header: tuple[str, str, str, str]


_LAB_STYLES: Mapping[str, _LabStyle] = {
    "style_a": _LabStyle(
        TableStyle(True, True, "LABORATORY REPORT"),
        "Patient:",
        "Born:",
        ("Test", "Result", "Unit", "Collected"),
    ),
    "style_b": _LabStyle(
        TableStyle(True, False, "Summary of measurements from our bench"),
        "Prepared for",
        "Date of birth",
        ("Analyte", "Value", "Units", "Sample date"),
    ),
    "style_c": _LabStyle(
        TableStyle(True, True, "FORM B-3 | MEASURED VALUES"),
        "1. Name ........",
        "2. Birth .......",
        ("Item", "Reading", "Measure", "Taken on"),
    ),
    "style_d": _LabStyle(
        TableStyle(False, False, "Findings issued to the requesting department"),
        "Person examined:",
        "Birth date:",
        ("Examination", "Finding", "Unit", "Drawn"),
    ),
    "style_e": _LabStyle(
        TableStyle(True, False, "Bench sheet"),
        "For:",
        "DOB:",
        ("Assay", "Outcome", "Unit", "Day"),
    ),
    "style_f": _LabStyle(
        TableStyle(False, True, "Record of completed analyses"),
        "Name on file:",
        "Birthday on file:",
        ("Analysis", "Amount", "Unit", "Received"),
    ),
}


@dataclass(frozen=True, slots=True)
class DocumentSet:
    """Files keyed by path relative to the H2 fixture directory."""

    files: Mapping[str, bytes]
    counts: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class _Rendered:
    """One document version before scanning."""

    tenant_id: str
    patient_id: str
    document_id: str
    version: int
    sources: tuple[str, ...]
    content: bytes
    truth: PageTruth
    is_request_form: bool

    def path(self, rendition: int) -> str:
        """Neutral name: a number tells the copies apart without describing them."""
        name = f"{self.document_id}.v{self.version}.r{rendition}.pdf"
        return f"documents/{self.tenant_id}/{self.patient_id}/{name}"


def _source(resource: Resource) -> str:
    version = resource["meta"]["versionId"]
    return f"{resource['resourceType']}/{resource['id']}/_history/{version}"


def _family(patient_id: str) -> str:
    return template_family_of(int(patient_id.rsplit("_", 1)[1]))


def _text_documents(bundle: CorpusBundle, templates: Templates) -> list[_Rendered]:
    """Render each document version whose text differs from the version before it."""
    assert bundle.patient_id is not None
    style = templates[_family(bundle.patient_id)]
    rendered: list[_Rendered] = []
    previous: dict[str, str] = {}
    for resource in bundle.resources:
        if resource["resourceType"] != "DocumentReference":
            continue
        text = base64.b64decode(resource["content"][0]["attachment"]["data"]).decode("utf-8")
        if previous.get(resource["id"]) == text:
            continue
        previous[resource["id"]] = text
        content, truth = render_text(text, locate_fields(text, style))
        rendered.append(
            _Rendered(
                bundle.tenant_id,
                bundle.patient_id,
                from_fhir_id(resource["id"]),
                int(resource["meta"]["versionId"]),
                (_source(resource),),
                content,
                truth,
                resource["type"]["coding"][0]["code"] in _REQUEST_FORMS,
            )
        )
    return rendered


def _laboratory_document(bundle: CorpusBundle, templates: Templates) -> _Rendered | None:
    """Collect the laboratory panels of a patient in one table, in the order of the reports."""
    assert bundle.patient_id is not None
    by_id = {f"{r['resourceType']}/{r['id']}": r for r in bundle.resources}
    panels = [r for r in bundle.resources if len(r.get("result", [])) > 1]
    if not panels:
        return None
    family = _family(bundle.patient_id)
    date_format = templates[family]["date_format"]
    style = _LAB_STYLES[family]
    results = [by_id[item["reference"]] for panel in panels for item in panel["result"]]
    rows = [
        (
            str(result["code"]["text"]),
            str(result["valueQuantity"]["value"]),
            str(result["valueQuantity"]["unit"]),
            datetime.fromisoformat(result["effectiveDateTime"]).strftime(date_format),
        )
        for result in results
    ]
    patient = next(r for r in bundle.resources if r["resourceType"] == "Patient")
    name = patient["name"][0]
    birth_date = datetime.fromisoformat(patient["birthDate"]).strftime(date_format)
    content, truth = render_table(
        style.table,
        (
            ("patient", style.patient_label, f"{' '.join(name['given'])} {name['family']}"),
            ("birth_date", style.birth_label, birth_date),
        ),
        style.header,
        rows,
        rotated=bundle.patient_id == ROTATED_PATIENT,
    )
    return _Rendered(
        bundle.tenant_id,
        bundle.patient_id,
        bundle.patient_id.replace("patient_", "labdoc_"),
        1,
        tuple(_source(r) for r in [*panels, *results]),
        content,
        truth,
        False,
    )


def _seed(document: _Rendered, rendition: int) -> int:
    return int.from_bytes(hashlib.sha256(document.path(rendition).encode()).digest()[:4])


def _scan_plan(
    documents: list[_Rendered], split_of: Mapping[str, DatasetSplit]
) -> list[tuple[_Rendered, int, str, ScanProfile]]:
    """Scan one request form per patient and every table; add one poor copy per split."""
    plan: list[tuple[_Rendered, int, str, ScanProfile]] = []
    seen_patients: set[str] = set()
    # The poor copy of a split is a table when the split has one, else a request form.
    hardest: dict[DatasetSplit, _Rendered] = {}
    for document in documents:
        first_form = document.is_request_form and document.patient_id not in seen_patients
        if first_form:
            seen_patients.add(document.patient_id)
        if first_form or document.truth.cells:
            plan.append((document, 2, "clean_scan", CLEAN_SCAN))
            split = split_of[document.patient_id]
            if split not in hardest or (document.truth.cells and not hardest[split].truth.cells):
                hardest[split] = document
    plan += [(document, 3, "poor_scan", POOR_SCAN) for document in hardest.values()]
    return plan


def readable_text(content: bytes) -> str:
    """Everything a reader can get from a PDF without OCR: page text and metadata."""
    reader = PdfReader(io.BytesIO(content))
    metadata = [str(value) for value in (reader.metadata or {}).values()]
    return "\n".join([*metadata, *(page.extract_text() for page in reader.pages)])


def require_no_document_leakage(
    files: Mapping[str, bytes],
    cases: tuple[OracleCase, ...],
    split_of: Mapping[str, DatasetSplit],
) -> float:
    """Search names, metadata, text and raw bytes for labels, and compare tables across splits."""
    markers = label_markers(cases) | _TRUTH_WORDS
    tables: list[tuple[DatasetSplit, frozenset[tuple[str, ...]]]] = []
    for path, content in files.items():
        if not path.startswith("documents/"):
            continue
        text = readable_text(content)
        searched = "\n".join([path, text, content.decode("latin-1")])
        found = sorted(marker for marker in markers if marker in searched)
        if found:
            raise ValidationError(f"Document leakage: {found[0]} in {path}")
        _, _, patient_id, name = path.split("/")
        if name.startswith("labdoc_") and name.endswith(".r1.pdf"):
            tables.append((split_of[patient_id], shingles(text)))
    highest = max(
        (
            jaccard(left, right)
            for index, (split, left) in enumerate(tables)
            for other, right in tables[index + 1 :]
            if split is not other
        ),
        default=0.0,
    )
    if highest >= NEAR_DUPLICATE_THRESHOLD:
        raise ValidationError(f"Document leakage: tables of two splits are {highest:.2f} similar")
    return highest


def build_document_set(data_directory: Path) -> DocumentSet:
    """Render, scan, audit and return every file; writing is up to the caller."""
    dataset: Dataset = build_dataset(data_directory)
    templates = load_corpus_inputs(data_directory).templates
    split_of = {case.patient_id: case.split for case in dataset.cases}
    documents: list[_Rendered] = []
    for bundle in dataset.corpus.bundles:
        if bundle.patient_id is not None:
            documents += _text_documents(bundle, templates)
            laboratory = _laboratory_document(bundle, templates)
            documents += [laboratory] if laboratory else []

    files: dict[str, bytes] = {}
    truth: dict[DatasetSplit, list[str]] = {split: [] for split in DatasetSplit}

    def add(document: _Rendered, rendition: int, kind: str, content: bytes, t: PageTruth) -> None:
        path = document.path(rendition)
        files[path] = content
        details = {
            "document_id": document.document_id,
            "version": document.version,
            "rendition": kind,
            "sources": document.sources,
        }
        truth[split_of[document.patient_id]].append(render_truth_line(path, t, details))

    for document in documents:
        add(document, 1, "digital", document.content, document.truth)
    plan = _scan_plan(documents, split_of)
    for document, rendition, kind, profile in plan:
        seed = _seed(document, rendition)
        content, moved = scan_pdf(document.content, document.truth, profile, seed)
        add(document, rendition, kind, content, moved)

    require_no_document_leakage(files, dataset.cases, split_of)
    hostile = build_hostile_samples()
    files |= {f"hostile/{name}": content for name, content in hostile.items()}
    for split, lines in truth.items():
        files[f"truth/{split.value}.jsonl"] = ("\n".join(sorted(lines)) + "\n").encode("utf-8")
    size = sum(map(len, files.values()))
    if size > MAX_SET_BYTES:
        raise ValidationError(f"The document set has {size} bytes, above the limit.")
    counts = {
        "digital": len(documents),
        "scans": len(plan),
        "poor_scans": sum(kind == "poor_scan" for _, _, kind, _ in plan),
        "tables": sum(bool(document.truth.cells) for document in documents),
        "hostile": len(hostile),
    }
    return DocumentSet(files, counts)
