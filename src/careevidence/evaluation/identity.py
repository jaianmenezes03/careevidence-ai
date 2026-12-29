"""Canonical hashes that identify outputs, candidates, case sets and scores."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection

from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CandidateExecution,
    CandidateManifest,
    CaseSubject,
    MetricResult,
    SetSubject,
)

_OUTPUT_FIELDS = {
    "task",
    "status",
    "failure_code",
    "retrieved",
    "context",
    "tool_calls",
    "output",
    "draft",
}
# The scorer and the judge are part of the identity: after an upgrade, a new value is a new
# score and not a conflict with the old one.
_KEY_FIELDS = {
    "origin",
    "dataset_version",
    "candidate_id",
    "candidate_sha256",
    "output_sha256",
    "seed",
    "repetition",
    "metric_id",
    "metric_version",
    "scorer_engine",
    "scorer_version",
    "scorer_config_sha256",
    "judge_model_revision",
    "judge_prompt_sha256",
}


def canonical_sha256(value: object) -> str:
    """Hash JSON data so that the order of its keys does not matter."""
    text = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )
    return hashlib.sha256(text.encode()).hexdigest()


def candidate_sha256(manifest: CandidateManifest) -> str:
    return canonical_sha256(manifest.model_dump(mode="json"))


def output_sha256(execution: CandidateExecution) -> str:
    """Hash everything a scorer can read, not only the generated text."""
    return canonical_sha256(execution.model_dump(mode="json", include=_OUTPUT_FIELDS))


def set_subject(case_ids: Collection[str]) -> SetSubject:
    """Identify a set of cases by its members, in any order."""
    require(bool(case_ids), "A set of cases must not be empty.")
    require(len(set(case_ids)) == len(case_ids), "A case is repeated in the set.")
    return SetSubject(
        kind="set", members_sha256=canonical_sha256(sorted(case_ids)), size=len(case_ids)
    )


def result_key(result: MetricResult) -> str:
    """Deduplication key of one score."""
    subject = result.subject
    if isinstance(subject, CaseSubject):
        identity = [subject.kind, subject.case_id]
        # A whole case keeps the key it had before queries existed.
        if subject.query_id is not None:
            identity.append(subject.query_id)
    else:
        identity = [subject.kind, subject.members_sha256]
    fields = result.model_dump(mode="json", include=_KEY_FIELDS)
    return canonical_sha256(fields | {"subject": identity})
