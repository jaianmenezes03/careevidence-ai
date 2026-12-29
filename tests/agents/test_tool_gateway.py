"""What the tools answer, what they cost and what the gateway records."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Barrier, Thread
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
from careevidence.ingestion.policies import load_policy_registry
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

POLICIES = Path(__file__).parents[2] / "data" / "policies"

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
        assert record["status"] == view.status
    assert any(record["status"] for record in content["records"])
    (patient,) = (r for r in content["records"] if r["origin"]["reference"].startswith("Patient/"))
    assert patient["facts"] == {}
    form = next(r for r in content["records"] if "signed" in r["facts"])
    assert set(form["facts"]) == {"code", "name", "description", "document_status", "signed"}


def test_patient_context_includes_the_request_itself() -> None:
    result = Setup().call("get_patient_context", record_types=["ServiceRequest"])
    found = {r["origin"]["reference"] for r in json.loads(result.content)["records"]}
    assert str(CASE.request.pointer.reference) in found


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


def test_policy_requirements_keep_their_conditions_and_the_drafts() -> None:
    policy_id = "fictional-policy-device"
    setup = Setup(binding=replace(Setup().binding, policy_id=policy_id))
    content = json.loads(setup.call("get_policy_requirements", policy_id=policy_id).content)
    family = load_policy_registry(POLICIES).get(policy_id)
    revision = family.resolve(CASE.as_of)
    assert revision is not None
    assert content["undated_revisions"] == [r.revision for r in family.undated_revisions] != []
    found = [
        (r["requirement_id"], r["signature_required"], r["max_age_days"])
        for r in content["requirements"]
    ]
    assert found == [
        (r.requirement_id, r.signature_required, r.max_age_days) for r in revision.requirements
    ]
    assert any(signature for _, signature, _ in found)
    assert any(age for _, _, age in found)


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
            assert hop["kind"] in ARGUMENTS["get_case_graph"]["kinds"]


def test_case_graph_stops_at_the_depth_asked_for() -> None:
    kinds = ["encounter"]  # request -> visit <- another record of that visit
    content = json.loads(Setup().call("get_case_graph", kinds=kinds, max_depth=2).content)
    assert [len(path["hops"]) for path in content["paths"]] == [1, 2]
    result = denied(Setup(), lambda s: s.call("get_case_graph", kinds=kinds, max_depth=1))
    assert result == ("limit_reached", DenialReason.TRAVERSAL_LIMIT)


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
        FakeTool(lambda: EchoOutput(items=("é" * 50,))),  # 64 letters, but 114 bytes
    ],
)
def test_answer_over_a_limit_is_refused_and_not_cut(tool: FakeTool) -> None:
    setup = Setup(tools=[tool])
    assert denied(setup, call_fake) == ("limit_reached", DenialReason.OUTPUT_LIMIT)
    assert setup.budget.left == replace(PLENTY, calls=PLENTY.calls - 1)


def test_answer_exactly_at_every_limit_is_allowed() -> None:
    now = [0.0]
    empty = len(EchoOutput(items=("a", "b", "")).model_dump_json())
    full = EchoOutput(items=("a", "b", "c" * (100 - empty)))

    def exact() -> EchoOutput:
        now[0] += 5
        return full

    setup = Setup(tools=[FakeTool(exact)], timer=lambda: now[0])
    assert call_fake(setup).content == full.model_dump_json()
    (record,) = setup.audit.records
    assert (record.record_count, record.byte_count) == (3, 100)


def test_audit_counts_bytes_and_not_letters() -> None:
    setup = Setup(tools=[FakeTool(lambda: EchoOutput(items=("é",)))])
    content = call_fake(setup).content
    assert setup.audit.records[-1].byte_count == len(content.encode()) == len(content) + 1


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


def test_budget_changes_wait_for_each_other() -> None:
    budget = Budget(PLENTY)
    call = CallLimits(records=1, bytes=1, seconds=1)
    for change in (
        lambda: budget.reserve(call),
        lambda: budget.settle(call, records=1, bytes_=1, seconds=1),
    ):
        other = Thread(target=change, daemon=True)
        with budget._lock:
            other.start()
            other.join(0.1)
            assert other.is_alive()
        other.join(10)
        assert not other.is_alive()


@pytest.mark.parametrize(
    "change", [{"roles": frozenset()}, {"name": ""}, {"version": ""}, {"description": ""}]
)
def test_definition_needs_its_roles_and_text(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(FakeTool().definition, **change)


def test_limits_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        CallLimits(records=0, bytes=1, seconds=1)
