"""Strict records for what a candidate produced and how it was scored (ADR-036).

A candidate record keeps wrong scopes, invented IDs and broken quotes as they came. Scorers
must see those errors, so only the shape is checked here. Labels never enter these records.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from math import isclose
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    model_validator,
)

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.evaluation.metrics import CATALOG


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


Name = Annotated[str, Field(min_length=1, max_length=200)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
ReasonCode = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
Text = Annotated[str, Field(repr=False)]
Amount = Annotated[float, Field(ge=0)]
Count = Annotated[int, Field(ge=0)]
Arguments = Annotated[dict[str, JsonValue], Field(repr=False)]
Instant = Annotated[AwareDatetime, AfterValidator(_to_utc)]


class Record(BaseModel):
    """Immutable, no coercion, no unknown field, and no content inside error messages."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )


class Origin(StrEnum):
    """Whether a candidate really ran, or a person wrote the record by hand."""

    MEASURED = "measured"
    SIMULATED = "simulated"


class PageLocation(Record):
    kind: Literal["page"]
    page: int
    box: tuple[float, float, float, float]
    quote: Text
    span_start: int
    span_end: int
    cell: tuple[int, int] | None = None


class FhirLocation(Record):
    kind: Literal["fhir"]
    reference: Name
    json_pointer: str


class PolicyLocation(Record):
    kind: Literal["policy"]
    policy_id: Name
    revision: Name
    section: Name
    effective_from: Instant


class Evidence(Record):
    """Evidence as the candidate reported it, not yet verified."""

    evidence_id: Name
    tenant_id: Name
    patient_id: Name | None
    source_id: Name
    source_version: Name
    source_sha256: Sha256
    location: Annotated[PageLocation | FhirLocation | PolicyLocation, Field(discriminator="kind")]


class Passage(Record):
    """Characters ``[start, end)`` of the source text of one evidence of the item."""

    evidence_id: Name
    start: Count
    end: Count

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.end <= self.start:
            raise ValueError("a passage must not be empty")
        return self


class RetrievedItem(Record):
    """One ranked retrieval unit, the evidence it carries and the text it was cut from."""

    item_id: Name
    rank: int
    score: float
    evidence: Annotated[tuple[Evidence, ...], Field(min_length=1)]
    passages: tuple[Passage, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not {p.evidence_id for p in self.passages} <= {e.evidence_id for e in self.evidence}:
            raise ValueError("a passage must point to evidence of its item")
        return self


class ContextItem(Record):
    """Text delivered to the generator, in the order of delivery."""

    item_id: Name
    text: Text
    evidence: Annotated[tuple[Evidence, ...], Field(min_length=1)]


class ToolCall(Record):
    """Tool call with sanitized arguments."""

    name: Name
    arguments: Arguments


class RequirementClaim(Record):
    requirement_id: Name
    status: RequirementStatus


class Draft(Record):
    """Claims parsed from the raw output."""

    abstained: bool
    policy_id: Name | None = None
    policy_revision: Name | None = None
    requirements: tuple[RequirementClaim, ...] = ()
    citations: tuple[Evidence, ...] = ()

    @property
    def answers(self) -> bool:
        """A draft that says it abstains and still makes claims has answered."""
        return not self.abstained or bool(self.requirements)


class CandidateManifest(Record):
    """Every revision that can change what a candidate produces."""

    candidate_id: Name
    code_sha: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    config_sha256: Sha256
    prompt_sha256: Sha256 | None = None
    model_revision: Name | None = None
    embedding_revision: Name | None = None
    reranker_revision: Name | None = None
    index_revision: Name | None = None
    policy_revision: Name | None = None


class Task(StrEnum):
    """What the candidate was asked for."""

    RETRIEVAL = "retrieval"
    DRAFT = "draft"


class ExecutionStatus(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"


class CandidateExecution(Record):
    """What one candidate produced for one case, or one query of it, seed and repetition."""

    schema_version: Literal[1]
    origin: Origin
    dataset_version: Name
    split: DatasetSplit
    case_id: Name
    query_id: Name | None = None
    candidate: CandidateManifest
    seed: Count
    repetition: Annotated[int, Field(ge=1)]
    execution_id: Name
    trace_id: Name | None = None
    task: Task
    status: ExecutionStatus
    failure_code: ReasonCode | None = None
    retrieved: tuple[RetrievedItem, ...] = ()
    context: tuple[ContextItem, ...] = ()
    tool_calls: tuple[ToolCall, ...] = ()
    output: Annotated[str | None, Field(repr=False)] = None
    draft: Annotated[Draft | None, Field(repr=False)] = None
    latency_ms: Amount | None = None
    input_tokens: Count | None = None
    output_tokens: Count | None = None
    cost_usd: Amount | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        failed = self.status is ExecutionStatus.FAILED
        if failed != (self.failure_code is not None):
            raise ValueError("a failure code is required for a failure, and only for it")
        if self.draft is not None and self.output is None:
            raise ValueError("a draft needs the raw output it was parsed from")
        if self.query_id is not None and self.task is not Task.RETRIEVAL:
            raise ValueError("only a retrieval execution answers a single query")
        if self.task is Task.RETRIEVAL and self.output is not None:
            raise ValueError("a retrieval execution has no generated output")
        if self.task is Task.DRAFT and not failed and self.output is None:
            raise ValueError("a completed draft execution needs its raw output")
        if [item.rank for item in self.retrieved] != list(range(1, len(self.retrieved) + 1)):
            raise ValueError("retrieved items must be in rank order, without gaps")
        return self


class CaseSubject(Record):
    """One case, or one query of it when ``query_id`` is given."""

    kind: Literal["case"]
    case_id: Name
    execution_id: Name
    query_id: Name | None = None


class SetSubject(Record):
    """A group of cases scored together. Build it with ``identity.set_subject``."""

    kind: Literal["set"]
    members_sha256: Sha256
    size: Annotated[int, Field(ge=1)]


class ResultStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"
    NOT_APPLICABLE = "not_applicable"
    SKIPPED = "skipped"


class Finding(Record):
    """Why one item lowered the score."""

    reason_code: ReasonCode
    item_id: Name


class MetricResult(Record):
    """One score, or the recorded reason why there is none."""

    schema_version: Literal[1]
    origin: Origin
    dataset_version: Name
    split: DatasetSplit
    subject: Annotated[CaseSubject | SetSubject, Field(discriminator="kind")]
    candidate_id: Name
    candidate_sha256: Sha256
    output_sha256: Sha256
    seed: Count
    repetition: Annotated[int, Field(ge=1)]
    metric_id: Name
    metric_version: Annotated[int, Field(ge=1)]
    scorer_engine: Name
    scorer_version: Name
    scorer_config_sha256: Sha256
    judge_model_revision: Name | None = None
    judge_prompt_sha256: Sha256 | None = None
    status: ResultStatus
    value: float | None = None
    reason_code: ReasonCode | None = None
    numerator: Amount | None = None
    denominator: Annotated[float, Field(gt=0)] | None = None
    findings: tuple[Finding, ...] = ()
    trace_id: Name | None = None
    scoring_latency_ms: Amount | None = None
    scoring_cost_usd: Amount | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        definition = CATALOG.get(self.metric_id, self.metric_version)
        if definition is None:
            raise ValueError("the metric version is not in the catalog")
        if self.subject.kind != definition.subject:
            raise ValueError("the metric does not score this kind of subject")
        if self.status is not ResultStatus.SUCCESS:
            self._check_missing(always_applies=definition.not_applicable_when is None)
            return self
        if self.reason_code is not None:
            raise ValueError("a successful score has findings, not a reason code")
        if self.value is None or not definition.minimum <= self.value <= definition.maximum:
            raise ValueError("a successful score needs a value inside the metric range")
        self._check_counts(self.value)
        return self

    def _check_missing(self, *, always_applies: bool) -> None:
        if self.reason_code is None:
            raise ValueError("a missing score needs a reason code")
        if (self.value, self.numerator, self.denominator) != (None, None, None) or self.findings:
            raise ValueError("a missing score has no value, counts or findings")
        if self.status is ResultStatus.NOT_APPLICABLE and always_applies:
            raise ValueError("this metric always applies")

    def _check_counts(self, value: float) -> None:
        if (self.numerator is None) != (self.denominator is None):
            raise ValueError("numerator and denominator come together")
        if self.numerator is None or self.denominator is None:
            return
        if not isclose(value, self.numerator / self.denominator, rel_tol=1e-9, abs_tol=1e-12):
            raise ValueError("the value does not match its counts")
