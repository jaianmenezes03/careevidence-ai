"""What a tool is: strict schemas, roles, limits and a hash that covers all of them."""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from careevidence.agents.policy.budget import CallLimits
from careevidence.domain.entities import Role
from careevidence.domain.fhir import FhirScope
from careevidence.domain.validation import require

DomainId = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ToolInput(_Strict):
    """Arguments from the model. They never choose a tenant, a patient or a role."""


class CaseInput(ToolInput):
    """Arguments about the bound case. The IDs must match it and never select another."""

    request_id: DomainId


class ToolOutput(_Strict, ABC):
    @property
    @abstractmethod
    def record_count(self) -> int:
        """Items charged to the budget."""


@dataclass(frozen=True, slots=True)
class ToolContext:
    """The scope a tool works in. It comes from the gateway."""

    scope: FhirScope
    assigned_patient_ids: frozenset[str]
    request_id: str
    policy_id: str
    as_of: datetime


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """The published contract of a tool. Change the version with anything else."""

    name: str
    version: str
    description: str
    roles: frozenset[Role]
    limits: CallLimits
    input_type: type[ToolInput]
    output_type: type[ToolOutput]

    def __post_init__(self) -> None:
        require(bool(self.name and self.version and self.description), "Tool text is mandatory.")
        require(bool(self.roles), "A tool must name the roles that may call it.")

    @property
    def input_schema(self) -> dict[str, Any]:
        return self.input_type.model_json_schema()

    @property
    def output_schema(self) -> dict[str, Any]:
        return self.output_type.model_json_schema(mode="serialization")

    @property
    def sha256(self) -> str:
        material = {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "roles": sorted(self.roles),
            "limits": [self.limits.records, self.limits.bytes, self.limits.seconds],
            "input": self.input_schema,
            "output": self.output_schema,
        }
        canonical = json.dumps(material, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


class Tool(Protocol):
    """A definition with the code that answers it."""

    @property
    def definition(self) -> ToolDefinition: ...

    def run(self, context: ToolContext, arguments: Any) -> ToolOutput:
        """Answer ``arguments``, an instance of ``definition.input_type``."""
        ...
