"""The three tools whose sources exist today."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Literal, Protocol

from pydantic import Field, field_validator

from careevidence.agents.graph.model import EdgeKind
from careevidence.agents.graph.ports import (
    MAX_DEPTH,
    CaseGraphStore,
    CaseScope,
    Direction,
    Hop,
    TraversalQuery,
)
from careevidence.agents.policy.budget import CallLimits
from careevidence.agents.tools.definition import (
    DomainId,
    Tool,
    ToolContext,
    ToolDefinition,
    ToolInput,
    ToolOutput,
    _Strict,
)
from careevidence.domain.entities import PATIENT_READING_ROLES
from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.fhir import FhirReference, ResourceType, ResourceView, SourcePointer
from careevidence.domain.policy import EvidenceKind, PolicyFamily
from careevidence.domain.ports import FhirReadPort

_T = ResourceType

# The facts each type may show. A field that is not here never leaves the tool.
_FACTS: Mapping[ResourceType, frozenset[str]] = {
    _T.PATIENT: frozenset(),
    _T.ENCOUNTER: frozenset({"code", "name", "start", "end"}),
    _T.SERVICE_REQUEST: frozenset({"code", "name"}),
    _T.OBSERVATION: frozenset({"code", "name"}),
    _T.DIAGNOSTIC_REPORT: frozenset({"code", "name"}),
    _T.CONDITION: frozenset({"code", "name"}),
    _T.DOCUMENT_REFERENCE: frozenset({"code", "name", "description", "document_status", "signed"}),
    _T.COVERAGE: frozenset({"start", "end"}),
    _T.QUESTIONNAIRE_RESPONSE: frozenset({"questionnaire"}),
}

RecordType = Literal[
    "Patient",
    "Encounter",
    "ServiceRequest",
    "Observation",
    "DiagnosticReport",
    "Condition",
    "DocumentReference",
    "Coverage",
    "QuestionnaireResponse",
]


class PolicyReader(Protocol):
    """Reads fictional policies. A missing one raises ``NotFoundError``."""

    def get(self, policy_id: str) -> PolicyFamily: ...


class Origin(_Strict):
    """The exact version that states a fact."""

    reference: str
    source_system: str
    content_sha256: str
    recorded_at: datetime
    effective_at: datetime | None


def _origin(pointer: SourcePointer) -> Origin:
    return Origin(
        reference=str(pointer.reference),
        source_system=pointer.source_system,
        content_sha256=pointer.content_sha256,
        recorded_at=pointer.recorded_at,
        effective_at=pointer.effective_at,
    )


class PatientContextInput(ToolInput):
    record_types: Annotated[tuple[RecordType, ...], Field(min_length=1, max_length=9)]


class RecordFacts(_Strict):
    origin: Origin
    status: str | None
    facts: dict[str, str]


class PatientContextOutput(ToolOutput):
    request_id: str
    as_of: datetime
    records: tuple[RecordFacts, ...]

    @property
    def record_count(self) -> int:
        return len(self.records)


class GetPatientContext:
    definition = ToolDefinition(
        name="get_patient_context",
        version="1",
        description="List the records of the current case, of the types asked for, with their"
        " exact source versions.",
        roles=PATIENT_READING_ROLES,
        limits=CallLimits(records=100, bytes=65_536, seconds=10),
        input_type=PatientContextInput,
        output_type=PatientContextOutput,
    )

    def __init__(self, reader: FhirReadPort) -> None:
        self._reader = reader

    def run(self, context: ToolContext, arguments: PatientContextInput) -> PatientContextOutput:
        case = self._reader.get_patient_context(context.scope, context.request_id, context.as_of)
        if case.scope != context.scope or case.as_of != context.as_of:
            raise UpstreamDataError
        views = (case.request, *case.resources, *case.documents)
        return PatientContextOutput(
            request_id=context.request_id,
            as_of=context.as_of,
            records=tuple(
                _facts(view)
                for view in views
                if view.pointer.reference.resource_type.value in arguments.record_types
            ),
        )


def _facts(view: ResourceView) -> RecordFacts:
    allowed = _FACTS[view.pointer.reference.resource_type]
    return RecordFacts(
        origin=_origin(view.pointer),
        status=view.status,
        facts={name: value for name, value in view.attributes if name in allowed},
    )


class PolicyRequirementsInput(ToolInput):
    policy_id: DomainId


class Requirement(_Strict):
    requirement_id: str
    description: str
    evidence_kind: EvidenceKind
    signature_required: bool
    max_age_days: int | None


class PolicyRequirementsOutput(ToolOutput):
    """``revision`` is null when no revision is in force, which is not an empty checklist."""

    policy_id: str
    as_of: datetime
    revision: str | None
    requirements: tuple[Requirement, ...]
    undated_revisions: tuple[str, ...]

    @property
    def record_count(self) -> int:
        return len(self.requirements)


class GetPolicyRequirements:
    definition = ToolDefinition(
        name="get_policy_requirements",
        version="1",
        description="Give the revision of the current fictional policy in force at the review"
        " date and its requirements. A null revision means that none is in force.",
        roles=PATIENT_READING_ROLES,
        limits=CallLimits(records=50, bytes=32_768, seconds=5),
        input_type=PolicyRequirementsInput,
        output_type=PolicyRequirementsOutput,
    )

    def __init__(self, policies: PolicyReader) -> None:
        self._policies = policies

    def run(
        self, context: ToolContext, arguments: PolicyRequirementsInput
    ) -> PolicyRequirementsOutput:
        family = self._policies.get(context.policy_id)
        if family.policy_id != context.policy_id:
            raise UpstreamDataError
        revision = family.resolve(context.as_of)
        return PolicyRequirementsOutput(
            policy_id=family.policy_id,
            as_of=context.as_of,
            revision=None if revision is None else revision.revision,
            requirements=tuple(
                Requirement(
                    requirement_id=r.requirement_id,
                    description=r.description,
                    evidence_kind=r.evidence_kind,
                    signature_required=r.signature_required,
                    max_age_days=r.max_age_days,
                )
                for r in (() if revision is None else revision.requirements)
            ),
            undated_revisions=tuple(r.revision for r in family.undated_revisions),
        )


class CaseGraphInput(ToolInput):
    root: Annotated[str, Field(max_length=200)]
    kinds: Annotated[tuple[EdgeKind, ...], Field(min_length=1, max_length=len(EdgeKind))]
    direction: Direction
    max_depth: Annotated[int, Field(ge=1, le=MAX_DEPTH)]
    max_records: Annotated[int, Field(ge=1, le=50)]

    @field_validator("root")
    @classmethod
    def _is_reference(cls, value: str) -> str:
        try:
            FhirReference.parse(value)
        except ValidationError:
            raise ValueError("invalid reference") from None
        return value


class HopFacts(_Strict):
    start: str
    end: str
    kind: EdgeKind
    backward: bool  # followed from the target to the record that states it
    stated_by: Origin


class PathFacts(_Strict):
    hops: tuple[HopFacts, ...]


class CaseGraphOutput(ToolOutput):
    root: Origin
    paths: tuple[PathFacts, ...]

    @property
    def record_count(self) -> int:
        return len(self.paths)


class GetCaseGraph:
    definition = ToolDefinition(
        name="get_case_graph",
        version="1",
        description="Follow the allowed relationships between the records of the current case,"
        " from one record. Each hop names the exact version that states it.",
        roles=PATIENT_READING_ROLES,
        limits=CallLimits(records=50, bytes=262_144, seconds=10),
        input_type=CaseGraphInput,
        output_type=CaseGraphOutput,
    )

    def __init__(self, graphs: CaseGraphStore) -> None:
        self._graphs = graphs

    def run(self, context: ToolContext, arguments: CaseGraphInput) -> CaseGraphOutput:
        answer = self._graphs.traverse(
            CaseScope(context.scope, context.request_id, context.as_of),
            TraversalQuery(
                root=FhirReference.parse(arguments.root),
                kinds=frozenset(arguments.kinds),
                direction=arguments.direction,
                max_depth=arguments.max_depth,
                max_nodes=arguments.max_records,
            ),
        )
        edges = [hop.edge for path in answer.paths for hop in path.hops]
        if not all(context.scope.owns(edge.tenant_id, edge.patient_id) for edge in edges):
            raise UpstreamDataError
        return CaseGraphOutput(
            root=_origin(answer.root),
            paths=tuple(PathFacts(hops=tuple(map(_hop, path.hops))) for path in answer.paths),
        )


def _hop(hop: Hop) -> HopFacts:
    return HopFacts(
        start=str(hop.start),
        end=str(hop.end),
        kind=hop.edge.kind,
        backward=hop.backward,
        stated_by=_origin(hop.edge.source),
    )


def build_case_tools(
    reader: FhirReadPort, policies: PolicyReader, graphs: CaseGraphStore
) -> tuple[Tool, ...]:
    """Every tool that can be real today. One without its source is left out, never faked."""
    return (GetPatientContext(reader), GetPolicyRequirements(policies), GetCaseGraph(graphs))
