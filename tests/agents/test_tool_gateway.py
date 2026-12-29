"""What the tools answer, what they cost and what the gateway records."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from threading import Barrier
from typing import Any

import pytest

from careevidence.agents.policy.budget import Budget, CallLimits, Usage
from careevidence.agents.policy.ports import DenialReason, ToolDeniedError
from careevidence.agents.tools.case_tools import _FACTS, RecordType
from careevidence.agents.tools.definition import (
    CaseInput,
    ToolContext,
    ToolDefinition,
    ToolInput,
    ToolOutput,
)
from careevidence.domain.entities import PATIENT_READING_ROLES
from careevidence.domain.errors import ValidationError
from tests.agents.tool_support import (
    ARGUMENTS,
    CASE,
    CONTEXTS,
    NOW,
    PLENTY,
    REQUEST_ID,
    Setup,
    real_tools,
)

# Change a version together with its hash. The hash alone means that a published contract changed.
PINNED = {
    "get_patient_context": (
        "1",
        "576f350afb92700c69ca9138e3d2f93ef088874a71074d82e885d0ee21631123",
    ),
    "get_policy_requirements": (
        "1",
        "06f59a39cb30db21e1bbdff19146a43cae92822f5873a36516fdd4ce1b952636",
    ),
    "get_case_graph": (
        "1",
        "06089cf1b33783209afda64660561ddf2f725c4a67e2b88cc26d40770fe13290",
    ),
}


class EchoOutput(ToolOutput):
    items: tuple[str, ...]

    @property
    def record_count(self) -> int:
        return len(self.items)


@dataclass
class FakeTool:
    """A tool whose answer the test controls."""

    answer: Callable[[], Any] = lambda: EchoOutput(items=("a", "b"))
    limits: CallLimits = CallLimits(records=3, bytes=100, seconds=5)  # noqa: RUF009 - frozen

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            "fake", "1", "Fake.", PATIENT_READING_ROLES, self.limits, CaseInput, EchoOutput
        )

    def run(self, context: ToolContext, arguments: Any) -> Any:
        return self.answer()


def call_fake(setup: Setup) -> Any:
    return setup.call("fake", request_id=REQUEST_ID)


def denied(setup: Setup, act: Callable[[Setup], Any]) -> tuple[str, DenialReason | None]:
    with pytest.raises(ToolDeniedError) as caught:
        act(setup)
    return caught.value.code, setup.audit.records[-1].denied


def test_only_tools_with_a_real_source_are_registered() -> None:
    names = {definition.name for definition in Setup().gateway.definitions}
    assert names == set(ARGUMENTS)


def test_patient_context_gives_only_the_types_asked_for_and_the_listed_facts() -> None:
    content = json.loads(Setup().call("get_patient_context").content)
    views = {str(v.pointer.reference): v for v in (CASE.request, *CASE.resources, *CASE.documents)}
    wanted = {"Patient", "Coverage", "DocumentReference"}
    assert {r["origin"]["reference"] for r in content["records"]} == {
        name for name in views if name.split("/")[0] in wanted
    }
    for record in content["records"]:
        view = views[record["origin"]["reference"]]
        assert record["origin"]["content_sha256"] == view.pointer.content_sha256
        assert record["facts"].items() <= dict(view.attributes).items()
    (patient,) = (r for r in content["records"] if r["origin"]["reference"].startswith("Patient/"))
    assert patient["facts"] == {}
    form = next(r for r in content["records"] if "signed" in r["facts"])
    assert set(form["facts"]) == {"code", "name", "description", "document_status", "signed"}


def test_every_record_type_that_can_be_asked_for_has_a_list_of_facts() -> None:
    assert {kind.value for kind in _FACTS} == set(RecordType.__args__)
    held = {v.pointer.reference.resource_type for c in CONTEXTS for v in (*c.resources, c.request)}
    assert held <= set(_FACTS)


def test_policy_requirements_are_those_in_force_at_the_review() -> None:
    content = json.loads(Setup().call("get_policy_requirements").content)
    assert content["revision"] == "v2"
    assert [r["requirement_id"] for r in content["requirements"]] == [
        "signed-referral",
        "active-coverage",
        "recent-visit-note",
    ]


def test_no_policy_in_force_is_a_null_revision() -> None:
    setup = Setup(binding=replace(Setup().binding, as_of=NOW.replace(year=2020)))
    content = json.loads(setup.call("get_policy_requirements").content)
    assert (content["revision"], content["requirements"]) == (None, [])


def test_case_graph_shows_the_version_and_hash_behind_each_hop() -> None:
    content = json.loads(Setup().call("get_case_graph").content)
    hashes = {
        str(v.pointer.reference): v.pointer.content_sha256
        for v in (CASE.request, *CASE.resources, *CASE.documents)
    }
    assert content["root"]["reference"] == str(CASE.request.pointer.reference)
    assert content["paths"]
    for path in content["paths"]:
        for hop in path["hops"]:
            origin = hop["stated_by"]
            assert origin["content_sha256"] == hashes[origin["reference"]]
            assert origin["reference"] == (hop["end"] if hop["backward"] else hop["start"])


@pytest.mark.parametrize("name", ARGUMENTS)
def test_allowed_call_is_audited_and_charged(name: str) -> None:
    setup = Setup()
    result = setup.call(name)
    (record,) = setup.audit.records
    assert (record.denied, record.tool, record.recorded_at) == (None, name, NOW)
    assert record.definition_sha256 == result.definition_sha256
    assert record.output_sha256 == hashlib.sha256(result.content.encode()).hexdigest()
    assert record.arguments_sha256 is not None
    assert record.record_count > 0
    assert record.byte_count == len(result.content.encode())
    assert setup.budget.left == replace(
        PLENTY,
        calls=PLENTY.calls - 1,
        records=PLENTY.records - record.record_count,
        bytes=PLENTY.bytes - record.byte_count,
    )


def test_published_definitions_are_pinned() -> None:
    found = {t.definition.name: (t.definition.version, t.definition.sha256) for t in real_tools()}
    assert found == PINNED


@pytest.mark.parametrize(
    "change",
    [
        {"version": "2"},
        {"description": "Other."},
        {"roles": frozenset(list(PATIENT_READING_ROLES)[:1])},
        {"limits": CallLimits(1, 1, 1)},
        {"input_type": type("Other", (ToolInput,), {"__annotations__": {"extra": str}})},
        {"output_type": type("Else", (EchoOutput,), {"__annotations__": {"extra": str}})},
    ],
)
def test_hash_covers_every_part_of_a_definition(change: dict[str, Any]) -> None:
    definition = FakeTool().definition
    assert replace(definition, **change).sha256 != definition.sha256


def test_two_tools_cannot_share_a_name() -> None:
    with pytest.raises(ValidationError):
        Setup(tools=[FakeTool(), FakeTool()])


@pytest.mark.parametrize(
    "limits",
    [
        replace(PLENTY, calls=0),
        replace(PLENTY, records=2),
        replace(PLENTY, bytes=99),
        replace(PLENTY, seconds=4.9),
    ],
)
def test_call_needs_budget_for_its_worst_case(limits: Usage) -> None:
    setup = Setup(tools=[FakeTool()], limits=limits)
    assert denied(setup, call_fake) == ("budget_exhausted", DenialReason.BUDGET)
    assert setup.budget.left == limits


@pytest.mark.parametrize(
    "tool",
    [
        FakeTool(lambda: EchoOutput(items=("a",) * 4)),
        FakeTool(lambda: EchoOutput(items=("a" * 100,))),
    ],
)
def test_answer_over_a_limit_is_refused_and_not_cut(tool: FakeTool) -> None:
    setup = Setup(tools=[tool])
    assert denied(setup, call_fake) == ("limit_reached", DenialReason.OUTPUT_LIMIT)
    assert setup.budget.left == replace(PLENTY, calls=PLENTY.calls - 1)


def test_late_answer_is_refused_and_its_real_time_is_charged() -> None:
    now = [0.0]

    def slow() -> EchoOutput:
        now[0] += 7
        return EchoOutput(items=())

    setup = Setup(tools=[FakeTool(slow)], limits=replace(PLENTY, seconds=9), timer=lambda: now[0])
    assert denied(setup, call_fake) == ("limit_reached", DenialReason.TIME_LIMIT)
    assert setup.budget.left.seconds == 2


def test_parallel_calls_cannot_overspend() -> None:
    together = Barrier(3, timeout=10)

    def answer() -> EchoOutput:
        together.wait()  # three calls run at the same moment, so none has settled yet
        return EchoOutput(items=("a",))

    # Enough records for three worst cases, and for many more real answers.
    setup = Setup(tools=[FakeTool(answer)], limits=replace(PLENTY, records=9))

    def attempt(_: int) -> str:
        try:
            call_fake(setup)
        except ToolDeniedError as error:
            return error.code
        return "allowed"

    with ThreadPoolExecutor(3) as pool:
        assert list(pool.map(attempt, range(3))) == ["allowed"] * 3
    assert setup.budget.left.records == 6

    budget = Budget(replace(PLENTY, records=9))
    worst = CallLimits(records=3, bytes=1, seconds=1)
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(lambda _: budget.reserve(worst), range(50))) == 3
    assert budget.left.records == 0


def test_limits_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        CallLimits(records=0, bytes=1, seconds=1)
