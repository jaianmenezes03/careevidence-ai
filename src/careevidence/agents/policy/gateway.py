"""The only way to run a tool. Every step can deny, and a denial returns no data (ADR-033)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from pydantic import ValidationError as SchemaError

from careevidence.agents.graph.ports import TraversalLimitError
from careevidence.agents.policy.budget import Budget
from careevidence.agents.policy.ports import (
    ActorDirectory,
    AuditRecord,
    AuditSink,
    CaseBinding,
    DenialCode,
    DenialReason,
    Subject,
    ToolDeniedError,
    code_of,
)
from careevidence.agents.tools.definition import (
    CaseInput,
    Tool,
    ToolContext,
    ToolDefinition,
    ToolInput,
    ToolOutput,
)
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import ClockPort
from careevidence.domain.validation import require

MAX_ARGUMENT_BYTES = 8_192


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Checked JSON, with the definition that shaped it."""

    tool: str
    definition_sha256: str
    content: str


class _Denied(Exception):  # noqa: N818 - control flow inside the gateway
    def __init__(self, reason: DenialReason, error: Exception | None = None) -> None:
        super().__init__(reason.value)
        self.reason = reason
        self.error_type = None if error is None else type(error).__name__


class ToolGateway:
    """Serves the registered tools for one bound case and one budget."""

    def __init__(
        self,
        binding: CaseBinding,
        tools: Iterable[Tool],
        *,
        directory: ActorDirectory,
        audit: AuditSink,
        budget: Budget,
        clock: ClockPort,
        timer: Callable[[], float],
    ) -> None:
        registered = tuple(tools)
        self._tools = {tool.definition.name: tool for tool in registered}
        require(len(self._tools) == len(registered), "Tool names must be unique.")
        self._binding = binding
        self._directory = directory
        self._audit = audit
        self._budget = budget
        self._clock = clock
        self._timer = timer

    @property
    def definitions(self) -> tuple[ToolDefinition, ...]:
        return tuple(tool.definition for tool in self._tools.values())

    def call(self, subject: Subject, name: str, arguments: Mapping[str, Any]) -> ToolResult:
        """Run one tool, or raise ``ToolDeniedError`` with nothing but a code."""
        tool = self._tools.get(name) if isinstance(name, str) else None
        try:
            record = AuditRecord(
                recorded_at=self._clock.now_utc(),
                tenant_id=subject.tenant_id,
                actor_id=subject.actor_id,
                request_id=self._binding.request_id,
                tool=None if tool is None else tool.definition.name,
                definition_sha256=None if tool is None else tool.definition.sha256,
                denied=None,
            )
        except Exception:
            raise ToolDeniedError(DenialCode.UNAVAILABLE) from None
        try:
            result, record = self._run(subject, tool, arguments, record)
        except Exception as error:
            denied = error if isinstance(error, _Denied) else _Denied(DenialReason.INTERNAL, error)
            self._write(replace(record, denied=denied.reason, error_type=denied.error_type))
            raise ToolDeniedError(code_of(denied.reason)) from None
        self._write(record)
        return result

    def _run(
        self,
        subject: Subject,
        tool: Tool | None,
        arguments: Mapping[str, Any],
        record: AuditRecord,
    ) -> tuple[ToolResult, AuditRecord]:
        if tool is None:
            raise _Denied(DenialReason.UNKNOWN_TOOL)
        actor = self._authorize(subject, tool.definition)
        given = self._parse(tool.definition, arguments)
        content, count = self._execute(tool, actor, given)
        return ToolResult(tool.definition.name, tool.definition.sha256, content), replace(
            record,
            arguments_sha256=_sha256(given.model_dump_json()),
            output_sha256=_sha256(content),
            record_count=count,
            byte_count=len(content.encode()),
        )

    def _authorize(self, subject: Subject, definition: ToolDefinition) -> ActorContext:
        actor = self._find_actor(subject)
        if actor.roles.isdisjoint(definition.roles):
            raise _Denied(DenialReason.ROLE)
        bound = self._binding
        if not actor.can_access_patient(bound.tenant_id, bound.patient_id):
            raise _Denied(DenialReason.PATIENT_SCOPE)
        return actor

    def _find_actor(self, subject: Subject) -> ActorContext:
        actor = self._directory.find(subject)
        if actor is None:
            raise _Denied(DenialReason.UNKNOWN_ACTOR)
        if (actor.tenant_id, actor.actor_id) != (subject.tenant_id, subject.actor_id):
            raise _Denied(DenialReason.INTERNAL)
        return actor

    def _parse(self, definition: ToolDefinition, arguments: Mapping[str, Any]) -> ToolInput:
        try:
            text = json.dumps(arguments, allow_nan=False)
            if len(text) > MAX_ARGUMENT_BYTES:
                raise _Denied(DenialReason.INPUT_SCHEMA)
            given = definition.input_type.model_validate_json(text)
        except (SchemaError, TypeError, ValueError, RecursionError):
            raise _Denied(DenialReason.INPUT_SCHEMA) from None
        bound = self._binding
        if isinstance(given, CaseInput) and (
            given.request_id != bound.request_id
            or getattr(given, "policy_id", bound.policy_id) != bound.policy_id
        ):
            raise _Denied(DenialReason.OTHER_CASE)
        return given

    def _execute(self, tool: Tool, actor: ActorContext, given: ToolInput) -> tuple[str, int]:
        limits = tool.definition.limits
        if not self._budget.reserve(limits):
            raise _Denied(DenialReason.BUDGET)
        started = self._timer()
        records = size = 0
        try:
            output = self._answer(tool, actor, given)
            content = _checked_json(tool.definition, output)
            count, length = output.record_count, len(content.encode())
            if count > limits.records or length > limits.bytes:
                raise _Denied(DenialReason.OUTPUT_LIMIT)
            if self._timer() - started > limits.seconds:
                raise _Denied(DenialReason.TIME_LIMIT)
            records, size = count, length
            return content, count
        finally:
            self._budget.settle(
                limits, records=records, bytes_=size, seconds=self._timer() - started
            )

    def _answer(self, tool: Tool, actor: ActorContext, given: ToolInput) -> ToolOutput:
        bound = self._binding
        try:
            context = ToolContext(
                scope=FhirScope(actor.actor_id, bound.tenant_id, bound.patient_id),
                assigned_patient_ids=actor.assigned_patient_ids,
                request_id=bound.request_id,
                policy_id=bound.policy_id,
                as_of=bound.as_of,
            )
            return tool.run(context, given)
        except NotFoundError:
            raise _Denied(DenialReason.MISSING_RECORD) from None
        except TraversalLimitError:
            raise _Denied(DenialReason.TRAVERSAL_LIMIT) from None

    def _write(self, record: AuditRecord) -> None:
        try:
            self._audit.write(record)
        except Exception:
            raise ToolDeniedError(DenialCode.UNAVAILABLE) from None


def _checked_json(definition: ToolDefinition, output: ToolOutput) -> str:
    """Serialize and validate again, because a tool can build a model without its checks."""
    try:
        if type(output) is not definition.output_type:
            raise _Denied(DenialReason.OUTPUT_SCHEMA)
        content = output.model_dump_json(warnings="error")
        definition.output_type.model_validate_json(content)
    except _Denied:
        raise
    except Exception as error:
        raise _Denied(DenialReason.OUTPUT_SCHEMA, error) from None
    return content


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
