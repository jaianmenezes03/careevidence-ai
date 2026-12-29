"""Schema validity: the raw output follows one named and versioned JSON Schema.

An output that is not JSON is a failure of the candidate, not of the scorer.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError
from pydantic import JsonValue

from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Draft,
    ExecutionStatus,
    Finding,
    MetricResult,
    Task,
)
from careevidence.evaluation.identity import canonical_sha256
from careevidence.evaluation.scorers.outcomes import CANDIDATE_FAILED, Score, Scorer
from careevidence.evaluation.strict_json import parse_strict

_ROOT = "output"
_MAX_ITEM_ID = 200
_DATE_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)")
_FORMATS = FormatChecker(formats=())


@_FORMATS.checks("date-time", raises=ValueError)
def _is_date_time(value: object) -> bool:
    """Require a real date with a time zone. JSON Schema applies a format only to text."""
    if not isinstance(value, str):
        return True
    return _DATE_TIME.fullmatch(value) is not None and bool(datetime.fromisoformat(value))


@dataclass(frozen=True, slots=True)
class OutputSchema:
    """The schema an output is promised to follow. Its content is part of the score identity."""

    name: str
    version: int
    content: Mapping[str, JsonValue] = field(repr=False)

    def __post_init__(self) -> None:
        require(bool(self.name) and self.version >= 1, "A schema needs a name and a version.")
        try:
            Draft202012Validator.check_schema(self.content)
        except SchemaError:
            raise ValidationError("The output schema is not a valid JSON Schema.") from None


# Owned here until H5 publishes the schema of its draft.
DRAFT_OUTPUT = OutputSchema("draft_output", 1, Draft.model_json_schema())


def score_schema(execution: CandidateExecution, schema: OutputSchema) -> MetricResult:
    """Score the raw output, not the draft somebody parsed from it."""
    require(execution.task is Task.DRAFT, "A retrieval execution has no output to validate.")
    config: dict[str, str | int] = {
        "schema": schema.name,
        "schema_version": schema.version,
        "schema_sha256": canonical_sha256(dict(schema.content)),
    }
    scorer = Scorer("schema.validity", config)
    if execution.status is ExecutionStatus.FAILED or execution.output is None:
        return scorer.score_case(execution, CANDIDATE_FAILED)
    findings = _findings(execution.output, schema)
    return scorer.score_case(execution, Score.ratio(0 if findings else 1, 1, findings))


def _findings(output: str, schema: OutputSchema) -> list[Finding]:
    """Name each place with an error. The content itself never enters a finding."""
    try:
        parsed = parse_strict(output)
        validator = Draft202012Validator(schema.content, format_checker=_FORMATS)
        paths = {
            "/".join((_ROOT, *map(str, error.absolute_path)))
            for error in validator.iter_errors(parsed)
        }
    except (ValueError, RecursionError):
        return [Finding(reason_code="malformed_json", item_id=_ROOT)]
    return [
        Finding(reason_code="schema_violation", item_id=path[:_MAX_ITEM_ID])
        for path in sorted(paths)
    ]
