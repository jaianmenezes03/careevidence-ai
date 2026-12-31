"""Find held-out data and mixed splits in evaluation material.

The full leakage audit, test split included, runs in the dataset build and in
``poe data-validate``. Here the test split is known only by the identifiers in its manifest.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.cases import (
    HELD_OUT,
    SplitManifest,
    load_cases,
    load_split_manifest,
)
from careevidence.evaluation.contracts import (
    CandidateExecution,
    CaseSubject,
    MetricResult,
    Origin,
)
from careevidence.ingestion.corpus import Corpus, load_corpus
from careevidence.ingestion.leakage import LeakageAudit, audit_leakage

_UNICODE_ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")
_SPACE_ESCAPE = re.compile(r"\\[bfnrt]")


class AuditKind(StrEnum):
    HELD_OUT_CASE = "held_out_case"
    HELD_OUT_PATIENT = "held_out_patient"
    HELD_OUT_GROUP = "held_out_group"
    HELD_OUT_SPLIT = "held_out_split"
    DERIVED_ACROSS_SPLITS = "derived_across_splits"
    MIXED_SPLITS = "mixed_splits"
    MIXED_ORIGINS = "mixed_origins"
    WRONG_SPLIT = "wrong_split"
    UNKNOWN_CASE = "unknown_case"
    UNKNOWN_SPLIT = "unknown_split"
    UNKNOWN_QUERY = "unknown_query"
    UNREADABLE = "unreadable"


@dataclass(frozen=True, slots=True)
class AuditFinding:
    kind: AuditKind
    detail: str


@dataclass(frozen=True, slots=True)
class DerivedCase:
    """A case written from another one, such as a paraphrase or a seeded error."""

    case_id: str
    split: DatasetSplit
    derived_from: str


def audit_open_splits(dataset_directory: Path) -> LeakageAudit:
    """Run the dataset audit over the splits it has, without the patients held out."""
    manifest = load_split_manifest(dataset_directory)
    held_out = manifest.held_out.patients
    corpus = load_corpus(dataset_directory / "fhir")
    open_corpus = Corpus(tuple(b for b in corpus.bundles if b.patient_id not in held_out))
    return audit_leakage(open_corpus, load_cases(dataset_directory, manifest.open_splits))


def audit_files(directory: Path, manifest: SplitManifest) -> tuple[AuditFinding, ...]:
    """Look for held-out identifiers in every file below a directory."""
    if not directory.is_dir():
        raise ValidationError("The directory to audit does not exist.")
    findings: list[AuditFinding] = []
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        name = path.relative_to(directory).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            findings.append(AuditFinding(AuditKind.UNREADABLE, f"{name} is not UTF-8 text"))
            continue
        findings += _held_out_identifiers(f"{name}\n{text}", name, manifest)
    return tuple(findings)


def audit_derivations(
    cases: Sequence[DerivedCase], manifest: SplitManifest
) -> tuple[AuditFinding, ...]:
    """Check that each derived case stays in the split its first ancestor belongs to."""
    parents: dict[str, str] = {}
    for case in cases:
        if case.case_id in parents or manifest.split_of(case.case_id) is not None:
            raise ValidationError(f"Case ID {case.case_id} is already in use.")
        parents[case.case_id] = case.derived_from
    findings = []
    for case in cases:
        origin = _first_ancestor(case.case_id, parents)
        split = manifest.split_of(origin)
        if split is None:
            kind = AuditKind.UNKNOWN_CASE
        elif split is HELD_OUT:
            kind = AuditKind.HELD_OUT_CASE
        elif split is not case.split:
            kind = AuditKind.DERIVED_ACROSS_SPLITS
        else:
            continue
        findings.append(AuditFinding(kind, f"{case.case_id} ({case.split}) comes from {origin}"))
    return tuple(findings)


def audit_records(
    records: Iterable[CandidateExecution | MetricResult], manifest: SplitManifest
) -> tuple[AuditFinding, ...]:
    """Check records that will be reported together.

    A set of cases is known only by its hash, so its members are checked through the
    executions they came from.
    """
    findings: list[AuditFinding] = []
    splits: set[DatasetSplit] = set()
    origins: set[Origin] = set()
    for number, record in enumerate(records, start=1):
        where = f"record {number}"
        splits.add(record.split)
        origins.add(record.origin)
        if record.split is HELD_OUT:
            findings.append(AuditFinding(AuditKind.HELD_OUT_SPLIT, where))
        elif record.split not in manifest.splits and record.origin is Origin.MEASURED:
            findings.append(AuditFinding(AuditKind.UNKNOWN_SPLIT, f"{record.split} in {where}"))
        findings += _held_out_identifiers(record.model_dump_json(), where, manifest)
        case_id, query_id = _case_and_query(record)
        if case_id is None:
            continue
        if (
            query_id is not None
            and record.origin is Origin.MEASURED
            and not manifest.has_query(case_id, query_id)
        ):
            detail = f"{query_id} of {case_id} in {where}"
            findings.append(AuditFinding(AuditKind.UNKNOWN_QUERY, detail))
        expected = manifest.split_of(case_id)
        if expected is None and record.origin is Origin.MEASURED:
            findings.append(AuditFinding(AuditKind.UNKNOWN_CASE, f"{case_id} in {where}"))
        elif expected not in (None, record.split):
            findings.append(AuditFinding(AuditKind.WRONG_SPLIT, f"{case_id} in {where}"))
    if len(splits) > 1:
        findings.append(AuditFinding(AuditKind.MIXED_SPLITS, ", ".join(sorted(splits))))
    if len(origins) > 1:
        findings.append(AuditFinding(AuditKind.MIXED_ORIGINS, ", ".join(sorted(origins))))
    return tuple(findings)


def require_clean(findings: Sequence[AuditFinding]) -> None:
    if findings:
        first = findings[0]
        raise ValidationError(
            f"Evaluation audit: {len(findings)} finding(s), first {first.kind}: {first.detail}"
        )


def _case_and_query(record: CandidateExecution | MetricResult) -> tuple[str | None, str | None]:
    source = record if isinstance(record, CandidateExecution) else record.subject
    if isinstance(source, CandidateExecution | CaseSubject):
        return source.case_id, source.query_id
    return None, None


def _first_ancestor(case_id: str, parents: Mapping[str, str]) -> str:
    """Follow the chain to its start; a cycle ends on one of its own derived cases."""
    seen: set[str] = set()
    while case_id in parents and case_id not in seen:
        seen.add(case_id)
        case_id = parents[case_id]
    return case_id


def _held_out_identifiers(text: str, where: str, manifest: SplitManifest) -> list[AuditFinding]:
    held_out = manifest.held_out
    plain = _unescape(text)
    identifiers = {
        AuditKind.HELD_OUT_CASE: held_out.cases,
        AuditKind.HELD_OUT_PATIENT: held_out.patients,
        AuditKind.HELD_OUT_GROUP: held_out.groups,
    }
    return [
        AuditFinding(kind, f"{identifier} in {where}")
        for kind, values in identifiers.items()
        for identifier in values
        if _mentions(plain, identifier)
    ]


def _unescape(text: str) -> str:
    """Undo JSON escapes, which would glue a letter to the identifier after a line break."""
    decoded = _UNICODE_ESCAPE.sub(lambda match: chr(int(match[1], 16)), text)
    return _SPACE_ESCAPE.sub(" ", decoded)


def _mentions(text: str, identifier: str) -> bool:
    """Match a whole identifier in any case, also in its FHIR form with dots."""
    pattern = "[._-]".join(re.escape(part) for part in identifier.split("_"))
    return re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", text, re.IGNORECASE) is not None
