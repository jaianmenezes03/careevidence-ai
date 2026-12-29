"""Every way to ask for something that is not allowed, and what leaks from the refusal."""

from __future__ import annotations

import itertools
import traceback
from dataclasses import asdict, replace
from typing import Any

import pytest

from careevidence.agents.policy.ports import (
    _CODES,
    AuditRecord,
    CaseBinding,
    DenialCode,
    DenialReason,
    Subject,
    ToolDeniedError,
    code_of,
)
from careevidence.agents.tools.case_tools import build_case_tools
from careevidence.domain.entities import PATIENT_READING_ROLES, ActorContext, Role
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.policy import PolicyFamily
from tests.agents.test_tool_gateway import EchoOutput, FakeTool, call_fake, denied
from tests.agents.tool_support import (
    ARGUMENTS,
    BINDING,
    CONTEXTS,
    PLENTY,
    REQUEST_ID,
    SUBJECT,
    Directory,
    Setup,
    actor,
    real_tools,
)

pytestmark = pytest.mark.security

ASSIGNMENTS = {
    "assigned": frozenset({BINDING.patient_id}),
    "other": frozenset({"patient_syn_99"}),
    "none": frozenset(),
}


@pytest.mark.parametrize("name", ARGUMENTS)
@pytest.mark.parametrize(("role", "patients"), list(itertools.product(Role, ASSIGNMENTS)))
def test_every_role_and_assignment_against_every_tool(name: str, role: Role, patients: str) -> None:
    who = actor(roles=frozenset({role}), assigned_patient_ids=ASSIGNMENTS[patients])
    setup = Setup(directory=Directory(who))
    if role in PATIENT_READING_ROLES and patients == "assigned":
        assert setup.call(name).content
        return
    expected = (
        ("not_found", DenialReason.PATIENT_SCOPE)
        if role in PATIENT_READING_ROLES
        else ("tool_not_allowed", DenialReason.ROLE)
    )
    assert denied(setup, lambda s: s.call(name)) == expected
    assert setup.budget.left == PLENTY


@pytest.mark.parametrize("name", ARGUMENTS)
def test_actor_of_another_tenant_never_reaches_the_case(name: str) -> None:
    other = Subject("tenant_beta", "reviewer")
    setup = Setup(directory=Directory(actor(tenant_id="tenant_beta")))
    assert denied(setup, lambda s: s.call(name, other))[0] == "not_found"


def test_unknown_actor_has_no_role() -> None:
    setup = Setup(directory=Directory(None))
    call = denied(setup, lambda s: s.call("get_case_graph"))
    assert call == ("tool_not_allowed", DenialReason.UNKNOWN_ACTOR)


@pytest.mark.parametrize("change", [{"tenant_id": "tenant_beta"}, {"actor_id": "admin"}])
def test_directory_that_answers_for_someone_else_is_an_error(change: dict[str, str]) -> None:
    setup = Setup(directory=Directory(actor(**change)))
    assert denied(setup, lambda s: s.call("get_case_graph"))[0] == "unavailable"


def test_removed_permission_works_on_the_next_call() -> None:
    setup = Setup()
    assert setup.call("get_patient_context").content
    setup.directory.actor = actor(assigned_patient_ids=frozenset())
    assert denied(setup, lambda s: s.call("get_patient_context"))[0] == "not_found"


@pytest.mark.parametrize(
    "name", ["search_evidence", "get_evidence_source", "run_sql", "", None, ["get_case_graph"]]
)
def test_unknown_tool_is_denied_and_its_name_is_not_recorded(name: Any) -> None:
    setup = Setup()
    result = denied(setup, lambda s: s.gateway.call(SUBJECT, name, {}))
    assert result == ("tool_not_allowed", DenialReason.UNKNOWN_TOOL)
    assert setup.audit.records[-1].tool is None


@pytest.mark.parametrize("name", ARGUMENTS)
@pytest.mark.parametrize(
    "extra", ["tenant_id", "patient_id", "actor_id", "role", "as_of", "comment"]
)
def test_field_that_the_schema_does_not_have_is_denied(name: str, extra: str) -> None:
    setup = Setup()
    result = denied(setup, lambda s: s.call(name, **{extra: "tenant_beta"}))
    assert result == ("invalid_input", DenialReason.INPUT_SCHEMA)
    assert setup.budget.left == PLENTY


LOOP: list[Any] = []
LOOP.append(LOOP)


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("get_patient_context", {"record_types": []}),
        ("get_patient_context", {"record_types": ["Practitioner"]}),
        ("get_patient_context", {"record_types": "Patient"}),
        ("get_patient_context", {"record_types": LOOP}),
        ("get_patient_context", {"record_types": {"Patient"}}),
        ("get_patient_context", {"request_id": "x' OR '1'='1"}),
        ("get_patient_context", {"request_id": "x" * 9000}),
        ("get_case_graph", {"root": "https://example.org/Patient/1"}),
        ("get_case_graph", {"root": "Patient/../1"}),
        ("get_case_graph", {"kinds": ["everything"]}),
        ("get_case_graph", {"kinds": []}),
        ("get_case_graph", {"max_depth": 7}),
        ("get_case_graph", {"max_depth": "3"}),
        ("get_case_graph", {"max_depth": float("nan")}),
        ("get_case_graph", {"max_records": 51}),
        ("get_policy_requirements", {"policy_id": None}),
    ],
)
def test_invalid_arguments_are_denied(name: str, change: dict[str, Any]) -> None:
    result = denied(Setup(), lambda s: s.call(name, **change))
    assert result == ("invalid_input", DenialReason.INPUT_SCHEMA)


def test_missing_foreign_and_forbidden_cases_give_the_same_answer() -> None:
    foreign = next(c for c in CONTEXTS if c.scope.tenant_id != BINDING.tenant_id)
    foreign_id = foreign.request.pointer.reference.resource_id.replace(".", "_")
    absent = Setup(binding=replace(BINDING, request_id="req_absent"))
    attempts = [
        (Setup(), "get_patient_context", {"request_id": foreign_id}),
        (Setup(), "get_patient_context", {"request_id": "req_absent"}),
        (Setup(), "get_policy_requirements", {"policy_id": "fictional-policy-device"}),
        (Setup(), "get_policy_requirements", {"policy_id": "no-such-policy"}),
        (absent, "get_patient_context", {"request_id": "req_absent"}),
        (absent, "get_case_graph", {"request_id": "req_absent"}),
        (Setup(), "get_case_graph", {"root": "Observation/absent"}),
        (Setup(directory=Directory(actor(assigned_patient_ids=frozenset()))), "get_case_graph", {}),
    ]
    answers = set()
    for setup, name, change in attempts:
        with pytest.raises(ToolDeniedError) as caught:
            setup.call(name, **change)
        answers.add((caught.value.code, caught.value.message, str(caught.value)))
    assert len(answers) == 1


def test_traversal_limit_is_denied_without_a_partial_answer() -> None:
    setup = Setup()
    result = denied(setup, lambda s: s.call("get_case_graph", max_records=1))
    assert result == ("limit_reached", DenialReason.TRAVERSAL_LIMIT)
    assert setup.audit.records[-1].output_sha256 is None


@pytest.mark.parametrize("name", ARGUMENTS)
def test_no_data_leaves_when_the_audit_fails(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    setup = Setup()

    def broken(record: AuditRecord) -> None:
        raise OSError("disk is full at /var/audit")

    monkeypatch.setattr(setup.audit, "write", broken)
    with pytest.raises(ToolDeniedError) as caught:
        setup.call(name)
    assert caught.value.code == "unavailable"
    with pytest.raises(ToolDeniedError) as refused:
        setup.call(name, comment="x")
    assert refused.value.code == "unavailable"


def fail() -> EchoOutput:
    raise RuntimeError("password=hunter2 for Maria")


def test_internal_error_shows_no_detail() -> None:
    setup = Setup(tools=[FakeTool(fail)])
    with pytest.raises(ToolDeniedError) as caught:
        call_fake(setup)
    assert caught.value.code == "unavailable"
    assert "hunter2" not in "".join(traceback.format_exception(caught.value))
    (record,) = setup.audit.records
    assert (record.denied, record.error_type) == (DenialReason.INTERNAL, "RuntimeError")
    assert "Maria" not in str(record)
    assert setup.budget.left == replace(PLENTY, calls=PLENTY.calls - 1)


class OtherOutput(EchoOutput):
    note: str = "more than the schema"


@pytest.mark.parametrize(
    "answer",
    [
        lambda: OtherOutput(items=()),
        lambda: EchoOutput.model_construct(items=(1,)),
        lambda: EchoOutput.model_construct(items=None),
        lambda: {"items": []},
        lambda: None,
    ],
)
def test_answer_that_breaks_its_schema_is_denied(answer: Any) -> None:
    result = denied(Setup(tools=[FakeTool(answer)]), call_fake)
    assert result == ("unavailable", DenialReason.OUTPUT_SCHEMA)


def test_failing_directory_denies() -> None:
    class Broken(Directory):
        def find(self, subject: Subject) -> ActorContext | None:
            raise ConnectionError

    setup = Setup(directory=Broken())
    assert denied(setup, lambda s: s.call("get_case_graph")) == (
        "unavailable",
        DenialReason.INTERNAL,
    )


def test_source_that_answers_for_another_case_is_an_error() -> None:
    """The tools check again what the sources give, whatever the source promised."""
    foreign = next(c for c in CONTEXTS if c.scope.tenant_id != BINDING.tenant_id)
    graphs = real_tools()[2]._graphs  # type: ignore[attr-defined]

    class Reader:
        def get_patient_context(self, *_: object) -> object:
            return foreign

    class Policies:
        def get(self, _: str) -> PolicyFamily:
            return real_tools()[1]._policies.get("fictional-policy-device")  # type: ignore[attr-defined]

    class Graphs:
        def traverse(self, scope: Any, query: Any) -> Any:
            answer = graphs.traverse(scope, query)
            hop = answer.paths[0].hops[0]
            edge = replace(hop.edge, patient_id="patient_syn_99")
            path = replace(answer.paths[0], hops=(replace(hop, edge=edge),))
            return replace(answer, paths=(path,))

    tools = build_case_tools(Reader(), Policies(), Graphs())  # type: ignore[arg-type]
    for name in ARGUMENTS:
        setup = Setup(tools=tools)
        assert denied(setup, lambda s, n=name: s.call(n)) == ("unavailable", DenialReason.INTERNAL)
        assert setup.audit.records[-1].error_type == "UpstreamDataError"


def test_context_of_another_date_is_an_error() -> None:
    late = replace(CONTEXTS[1], as_of=BINDING.as_of.replace(year=2030))

    class Reader:
        def get_patient_context(self, *_: object) -> object:
            return late

    tools = build_case_tools(Reader(), None, None)  # type: ignore[arg-type]
    result = denied(Setup(tools=tools), lambda s: s.call("get_patient_context"))
    assert result == ("unavailable", DenialReason.INTERNAL)


def test_tool_receives_the_scope_of_the_server() -> None:
    seen: list[Any] = []

    class Spy(FakeTool):
        def run(self, context: Any, arguments: Any) -> Any:
            seen.append(context)
            return super().run(context, arguments)

    call_fake(Setup(tools=[Spy()]))
    (context,) = seen
    assert context.scope == FhirScope("reviewer", BINDING.tenant_id, BINDING.patient_id)
    assert (context.request_id, context.policy_id, context.as_of) == (
        REQUEST_ID,
        BINDING.policy_id,
        BINDING.as_of,
    )


def test_audit_holds_no_names_text_or_arguments() -> None:
    setup = Setup()
    for name in ARGUMENTS:
        setup.call(name)
    for name, change in (("Maria Silva", {}), ("get_case_graph", {"root": "Maria Silva"})):
        with pytest.raises(ToolDeniedError):
            setup.call(name, **change)
    printed = " ".join(str(asdict(record)) for record in setup.audit.records)
    known = [
        value
        for view in (*CONTEXTS[1].resources, *CONTEXTS[1].documents)
        for name, value in view.attributes
        if name in {"name", "description", "birth_date"}
    ]
    assert known
    assert not [value for value in (*known, "Maria", BINDING.patient_id) if value in printed]


def test_every_reason_has_a_code_and_a_new_one_fails_closed() -> None:
    assert set(_CODES) == set(DenialReason)
    assert code_of("new reason") is DenialCode.UNAVAILABLE  # type: ignore[arg-type]


def test_binding_and_subject_need_valid_values() -> None:
    with pytest.raises(ValidationError):
        Subject("tenant/other", "reviewer")
    with pytest.raises(ValidationError):
        replace(BINDING, as_of=BINDING.as_of.replace(tzinfo=None))
    with pytest.raises(ValidationError):
        CaseBinding("tenant_alpha", "../patient", REQUEST_ID, BINDING.as_of, BINDING.policy_id)
    assert SUBJECT.actor_id == "reviewer"
