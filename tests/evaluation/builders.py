"""Valid simulated records that each test changes in one place."""

from __future__ import annotations

from typing import Any

from careevidence.domain.dataset import DatasetSplit
from careevidence.evaluation.contracts import (
    CandidateExecution,
    CandidateManifest,
    CaseSubject,
    ContextItem,
    Draft,
    Evidence,
    ExecutionStatus,
    FhirLocation,
    MetricResult,
    Origin,
    ResultStatus,
    RetrievedItem,
    Task,
    ToolCall,
)

SHA_A = "a" * 64
SHA_B = "b" * 64


def evidence(**change: Any) -> Evidence:
    fields: dict[str, Any] = {
        "evidence_id": "ev_fixture_1",
        "tenant_id": "tenant_fixture",
        "patient_id": "patient_fixture",
        "source_id": "doc_fixture_1",
        "source_version": "1",
        "source_sha256": SHA_A,
        "location": FhirLocation(
            kind="fhir", reference="Observation/obs-1/_history/1", json_pointer="/status"
        ),
    }
    return Evidence(**(fields | change))


def manifest(**change: Any) -> CandidateManifest:
    fields: dict[str, Any] = {
        "candidate_id": "candidate_fixture",
        "code_sha": "0" * 40,
        "config_sha256": SHA_A,
    }
    return CandidateManifest(**(fields | change))


def execution(**change: Any) -> CandidateExecution:
    fields: dict[str, Any] = {
        "schema_version": 1,
        "origin": Origin.SIMULATED,
        "dataset_version": "fixtures-1",
        "split": DatasetSplit.TRAIN,
        "case_id": "case_fixture_1",
        "candidate": manifest(),
        "seed": 7,
        "repetition": 1,
        "execution_id": "execution_1",
        "task": Task.DRAFT,
        "status": ExecutionStatus.COMPLETED,
        "retrieved": (RetrievedItem(item_id="chunk_1", rank=1, score=0.5, evidence=(evidence(),)),),
        "context": (ContextItem(item_id="chunk_1", text="Signed form.", evidence=(evidence(),)),),
        "tool_calls": (ToolCall(name="get_policy", arguments={"b": 1, "a": [2]}),),
        "output": "{}",
        "draft": Draft(abstained=False, citations=(evidence(),)),
    }
    return CandidateExecution(**(fields | change))


def result(**change: Any) -> MetricResult:
    fields: dict[str, Any] = {
        "schema_version": 1,
        "origin": Origin.SIMULATED,
        "dataset_version": "fixtures-1",
        "split": DatasetSplit.TRAIN,
        "subject": CaseSubject(kind="case", case_id="case_fixture_1", execution_id="execution_1"),
        "candidate_id": "candidate_fixture",
        "candidate_sha256": SHA_A,
        "output_sha256": SHA_A,
        "seed": 7,
        "repetition": 1,
        "metric_id": "citation.validity",
        "metric_version": 1,
        "scorer_engine": "careevidence",
        "scorer_version": "1",
        "scorer_config_sha256": SHA_A,
        "status": ResultStatus.SUCCESS,
        "value": 0.5,
        "numerator": 1.0,
        "denominator": 2.0,
    }
    return MetricResult(**(fields | change))


def unscored(status: ResultStatus, reason: str = "judge_timeout", **change: Any) -> MetricResult:
    empty = {"value": None, "numerator": None, "denominator": None}
    return result(status=status, reason_code=reason, **(empty | change))
