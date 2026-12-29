"""One real case behind a gateway, with test doubles for the ports that have no adapter yet."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from careevidence.adapters.fhir import build_fixture_reader
from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.memory import InMemoryCaseGraphStore
from careevidence.agents.policy.budget import Budget, Usage
from careevidence.agents.policy.gateway import ToolGateway, ToolResult
from careevidence.agents.policy.ports import AuditRecord, CaseBinding, Subject
from careevidence.agents.tools.case_tools import build_case_tools
from careevidence.agents.tools.definition import Tool
from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.fhir import from_fhir_id
from careevidence.ingestion.policies import load_policy_registry
from tests.agents.test_graph_derivation import FIXTURES, corpus_contexts

NOW = datetime(2026, 6, 1, tzinfo=UTC)
PLENTY = Usage(calls=100, records=10_000, bytes=10_000_000, seconds=10_000)
CONTEXTS = tuple(corpus_contexts("train"))
CASE = CONTEXTS[1]  # patient 1 of tenant_alpha, with a policy in force
REQUEST_ID = from_fhir_id(CASE.request.pointer.reference.resource_id)
POLICY_ID = "fictional-policy-referral"
BINDING = CaseBinding(
    CASE.scope.tenant_id, CASE.scope.patient_id, REQUEST_ID, CASE.as_of, POLICY_ID
)
SUBJECT = Subject(CASE.scope.tenant_id, "reviewer")
REVIEWER = ActorContext(
    "reviewer", SUBJECT.tenant_id, frozenset({Role.REVIEWER}), frozenset({BINDING.patient_id})
)
ARGUMENTS: Mapping[str, dict[str, Any]] = {
    "get_patient_context": {
        "request_id": REQUEST_ID,
        "record_types": ["Patient", "Coverage", "DocumentReference"],
    },
    "get_policy_requirements": {"request_id": REQUEST_ID, "policy_id": POLICY_ID},
    "get_case_graph": {
        "request_id": REQUEST_ID,
        "root": str(CASE.request.pointer.reference.unversioned()),
        "kinds": ["related_request", "encounter"],
        "direction": "both",
        "max_depth": 3,
        "max_records": 50,
    },
}


@cache
def real_tools() -> tuple[Tool, ...]:
    return build_case_tools(
        build_fixture_reader(FIXTURES / "fhir"),
        load_policy_registry(Path(__file__).parents[2] / "data" / "policies"),
        InMemoryCaseGraphStore([derive_case_graph(context) for context in CONTEXTS]),
    )


class Clock:
    def now_utc(self) -> datetime:
        return NOW


@dataclass
class Directory:
    actor: ActorContext | None = REVIEWER

    def find(self, subject: Subject) -> ActorContext | None:
        return self.actor


@dataclass
class Audit:
    records: list[AuditRecord] = field(default_factory=list)

    def write(self, record: AuditRecord) -> None:
        self.records.append(record)


@dataclass
class Setup:
    """A gateway with every part within reach of the test."""

    tools: Iterable[Tool] = field(default_factory=real_tools)
    binding: CaseBinding = BINDING
    directory: Directory = field(default_factory=Directory)
    audit: Audit = field(default_factory=Audit)
    limits: Usage = PLENTY
    timer: Callable[[], float] = lambda: 0.0

    def __post_init__(self) -> None:
        self.budget = Budget(self.limits)
        self.gateway = ToolGateway(
            self.binding,
            self.tools,
            directory=self.directory,
            audit=self.audit,
            budget=self.budget,
            clock=Clock(),
            timer=self.timer,
        )

    def call(self, name: str, subject: Subject = SUBJECT, **changes: Any) -> ToolResult:
        return self.gateway.call(subject, name, {**ARGUMENTS.get(name, {}), **changes})


def actor(**changes: Any) -> ActorContext:
    return replace(REVIEWER, **changes)
