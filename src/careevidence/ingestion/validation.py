"""Offline validation of the FHIR corpus: schema, dates, references, identity and codes.

JSON Schema does not cover every FHIR invariant, so passing here is not a conformance claim.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft6Validator

from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference, ResourceType, from_fhir_id, to_fhir_id
from careevidence.ingestion.corpus import Corpus, CorpusBundle, load_corpus, recorded_at
from careevidence.ingestion.fhir_builder import DOMAIN_ID_SYSTEM, TENANT_SYSTEM
from careevidence.ingestion.leakage import audit_leakage, require_no_leakage
from careevidence.ingestion.manifest import check_manifest
from careevidence.ingestion.oracle import load_oracle, resolve_json_path
from careevidence.ingestion.policies import load_policy_registry
from careevidence.ingestion.synthea import (
    LOCAL_CODE_SYSTEM,
    LOINC_SYSTEM,
    Resource,
    load_loinc_allowlist,
    load_seed,
)

_SCHEMA_FILE = "fhir-r4-4.0.1.schema.json.zip"
_SCHEMA_ARCHIVE_SHA256 = "75e5560da3cf503895a44c8ca7af17a83b4cca6c2cb5ba1883d2aec0d1cb5ac6"
_APPROVED_SYSTEMS = frozenset(
    {
        LOCAL_CODE_SYSTEM,
        TENANT_SYSTEM,
        LOINC_SYSTEM,
        "http://unitsofmeasure.org",
        "http://terminology.hl7.org/CodeSystem/v3-ActCode",
        "http://terminology.hl7.org/CodeSystem/condition-clinical",
    }
)
_DATE_LIKE = re.compile(r"\d{4}-\d{2}-\d{2}(T.*)?")


class IssueKind(StrEnum):
    SCHEMA = "schema"
    DATE = "date"
    REFERENCE = "reference"
    OWNERSHIP = "ownership"
    IDENTITY = "identity"
    TERMINOLOGY = "terminology"


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    kind: IssueKind
    location: str
    detail: str


@dataclass(frozen=True, slots=True)
class DatasetReport:
    files: int
    resource_versions: int
    cases: int
    issues: tuple[ValidationIssue, ...]


@cache
def load_fhir_schema(path: Path) -> dict[str, Any]:
    """Load the official R4 JSON Schema after verifying its pinned checksum."""
    archive = path.read_bytes()
    if hashlib.sha256(archive).hexdigest() != _SCHEMA_ARCHIVE_SHA256:
        raise ValidationError("FHIR schema archive does not match its pinned checksum.")
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        schema: dict[str, Any] = json.loads(bundle.read("fhir.schema.json"))
    return schema


@cache
def _validator(path: Path, resource_type: ResourceType) -> Draft6Validator:
    schema = load_fhir_schema(path)
    return Draft6Validator(
        {
            "$schema": schema["$schema"],
            "$ref": f"#/definitions/{resource_type.value}",
            "definitions": schema["definitions"],
        }
    )


def _nodes(value: Any) -> Iterator[Any]:
    """Yield a JSON value and everything nested in it."""
    yield value
    children = value.values() if isinstance(value, dict) else value
    if isinstance(value, dict | list):
        for child in children:
            yield from _nodes(child)


def _schema_issues(resource: Resource, schema_path: Path) -> Iterator[tuple[IssueKind, str]]:
    try:
        resource_type = ResourceType(resource["resourceType"])
    except ValueError:
        yield IssueKind.SCHEMA, "unsupported resource type"
        return
    for error in _validator(schema_path, resource_type).iter_errors(resource):
        yield IssueKind.SCHEMA, f"{error.json_path} violates {error.validator}"


def _date_issues(resource: Resource) -> Iterator[tuple[IssueKind, str]]:
    for node in _nodes(resource):
        if isinstance(node, str) and _DATE_LIKE.fullmatch(node):
            try:
                datetime.fromisoformat(node)
            except ValueError:
                yield IssueKind.DATE, "impossible calendar date"
        elif isinstance(node, dict) and {"start", "end"} <= node.keys():
            try:
                ordered = datetime.fromisoformat(node["start"]) <= datetime.fromisoformat(
                    node["end"]
                )
            except (TypeError, ValueError):
                continue  # already reported as a schema or calendar issue
            if not ordered:
                yield IssueKind.DATE, "period ends before it starts"


def _reference_issues(
    resource: Resource, reachable: frozenset[str]
) -> Iterator[tuple[IssueKind, str]]:
    for node in _nodes(resource):
        if isinstance(node, dict) and isinstance(node.get("reference"), str):
            try:
                target = str(FhirReference.parse(node["reference"]).unversioned())
            except ValidationError:
                yield IssueKind.REFERENCE, "unsupported reference form"
                continue
            if target not in reachable:
                yield IssueKind.REFERENCE, f"{target} is missing or belongs to someone else"


def _ownership_issues(resource: Resource, bundle: CorpusBundle) -> Iterator[tuple[IssueKind, str]]:
    tags = [
        t.get("code")
        for t in resource.get("meta", {}).get("tag", [])
        if t.get("system") == TENANT_SYSTEM
    ]
    if tags != [bundle.tenant_id]:
        yield IssueKind.OWNERSHIP, "tenant tag does not match the bundle"
    if bundle.patient_id is None:
        return
    patient = f"Patient/{to_fhir_id(bundle.patient_id)}"
    if resource["resourceType"] == "Patient":
        owner: Any = f"Patient/{resource['id']}"
    else:
        owner = (resource.get("subject") or resource.get("beneficiary") or {}).get("reference")
    if owner != patient:
        yield IssueKind.OWNERSHIP, "patient does not match the bundle"


def _identifier_issues(resource: Resource) -> Iterator[tuple[IssueKind, str]]:
    raw = resource.get("identifier")
    identifiers = raw if isinstance(raw, list) else [raw]
    try:
        expected = {"system": DOMAIN_ID_SYSTEM, "value": from_fhir_id(resource["id"])}
    except ValidationError:
        yield IssueKind.IDENTITY, "resource ID does not map to a domain identifier"
        return
    if identifiers != [expected]:
        yield IssueKind.IDENTITY, "domain identifier does not match the resource ID"


def _terminology_issues(
    resource: Resource, approved_loinc: frozenset[str]
) -> Iterator[tuple[IssueKind, str]]:
    for node in _nodes(resource):
        if not (isinstance(node, dict) and "system" in node and "code" in node):
            continue
        if node["system"] not in _APPROVED_SYSTEMS:
            yield IssueKind.TERMINOLOGY, f"code system {node['system']} is not approved"
        elif node["system"] == LOINC_SYSTEM and node["code"] not in approved_loinc:
            yield IssueKind.TERMINOLOGY, f"LOINC code {node['code']} was not reviewed"


def _history_issues(bundle: CorpusBundle) -> Iterator[ValidationIssue]:
    histories: dict[str, list[Resource]] = defaultdict(list)
    for resource in bundle.resources:
        histories[f"{resource['resourceType']}/{resource['id']}"].append(resource)
    for location, history in histories.items():
        try:
            versions = [int(r["meta"]["versionId"]) for r in history]
            times = [recorded_at(r) for r in history]
        except (KeyError, TypeError, ValueError, ValidationError):
            yield ValidationIssue(IssueKind.IDENTITY, location, "version metadata is incomplete")
            continue
        if versions != list(range(1, len(history) + 1)) or times != sorted(set(times)):
            yield ValidationIssue(IssueKind.IDENTITY, location, "version history is inconsistent")


def validate_corpus(corpus: Corpus, data_directory: Path) -> tuple[ValidationIssue, ...]:
    """Return every issue found in the corpus."""
    schema_path = data_directory / "schemas" / _SCHEMA_FILE
    approved_loinc = load_loinc_allowlist(data_directory / "synthea")
    ids = {
        (b.tenant_id, b.patient_id): frozenset(
            f"{r['resourceType']}/{r['id']}" for r in b.resources
        )
        for b in corpus.bundles
    }
    issues: list[ValidationIssue] = []
    for bundle in corpus.bundles:
        reachable = ids[(bundle.tenant_id, bundle.patient_id)] | ids.get(
            (bundle.tenant_id, None), frozenset()
        )
        issues += _history_issues(bundle)
        for resource in bundle.resources:
            location = f"{bundle.path}: {resource['resourceType']}/{resource['id']}"
            found = [
                *_schema_issues(resource, schema_path),
                *_date_issues(resource),
                *_reference_issues(resource, reachable),
                *_ownership_issues(resource, bundle),
                *_identifier_issues(resource),
                *_terminology_issues(resource, approved_loinc),
            ]
            issues += [ValidationIssue(kind, location, detail) for kind, detail in found]
    return tuple(issues)


def _check_gold_evidence(corpus: Corpus, data_directory: Path) -> int:
    """Audit leakage and resolve every gold locator; return the number of cases."""
    cases = load_oracle(data_directory / "fixtures" / "h1" / "oracle")
    require_no_leakage(audit_leakage(corpus, cases))
    resources = {
        (b.patient_id, f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}"): r
        for b in corpus.bundles
        for r in b.resources
    }
    for case in cases:
        for gold in (g for e in case.expected for g in e.gold_evidence):
            resource = resources.get((case.patient_id, str(gold.reference)))
            if resource is None:
                raise ValidationError(f"Gold evidence {gold.evidence_id} does not resolve.")
            resolve_json_path(resource, gold.json_path)
    return len(cases)


def validate_dataset(data_directory: Path) -> DatasetReport:
    """Validate files, rights, corpus, policies and labels of the whole dataset."""
    files = check_manifest(data_directory)
    load_seed(data_directory / "synthea")
    load_policy_registry(data_directory / "policies")
    corpus = load_corpus(data_directory / "fixtures" / "h1" / "fhir")
    issues = validate_corpus(corpus, data_directory)
    cases = 0 if issues else _check_gold_evidence(corpus, data_directory)
    return DatasetReport(files, sum(len(b.resources) for b in corpus.bundles), cases, issues)
