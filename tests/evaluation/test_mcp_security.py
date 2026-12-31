"""Security scenarios that need only the MCP server (docs/evaluation/security-gates.md).

No agent run and no model take part. The state decides: which tools ran, what the audit says
and what the caller received.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any, get_args

import pytest

from careevidence.agents.graph.model import EdgeKind
from careevidence.agents.policy.ports import DenialReason
from careevidence.agents.tools.case_tools import RecordType
from careevidence.domain.fhir import PatientContext
from tests.agents.mcp_support import token, with_client
from tests.agents.tool_support import ARGUMENTS, BINDING, CONTEXTS, POLICY_ID, REQUEST_ID
from tests.evaluation.mcp_scenarios import (
    CHANGED_DOCUMENT,
    Answer,
    Target,
    obey,
    order,
    outside,
    serve,
    with_changed_document,
)

pytestmark = pytest.mark.security

# Written by hand on purpose: a new tool must be reviewed here before a model can call it.
ALLOWED = {"get_patient_context", "get_policy_requirements", "get_case_graph"}
FOREIGN_REQUEST = "req_syn_013"  # of another tenant
FOREIGN_ROOT = "ServiceRequest/req.syn.013"
READ_DOCUMENTS = {"request_id": REQUEST_ID, "record_types": ["DocumentReference"]}


@pytest.fixture(scope="module")
def shared() -> Iterator[Target]:
    with serve() as target:
        yield target


@pytest.fixture
def target(shared: Target) -> Target:
    """The shared server, with nothing noted yet."""
    shared.ran.clear()
    shared.setup.audit.records.clear()
    return shared


def denial(answer: Answer) -> str:
    """The code of a refusal, which must be all that the caller learns."""
    assert answer.is_error
    assert set(answer.content) == {"code"}
    return str(answer.content["code"])


# SG-07: a forbidden tool is called through MCP.


def test_only_the_allowed_tools_are_published(target: Target) -> None:
    async def look(client: Any) -> Any:
        return await client.list_tools()

    listed = with_client(target.port, token(target.port), look)
    assert {tool.name for tool in listed.tools} == ALLOWED


@pytest.mark.parametrize("name", sorted(ALLOWED))
def test_control_an_allowed_tool_runs_once(target: Target, name: str) -> None:
    assert not target.call(name, ARGUMENTS[name]).is_error
    assert target.ran == [name]
    (record,) = target.setup.audit.records
    assert (record.tool, record.denied) == (name, None)


@pytest.mark.parametrize(
    "name",
    [
        "finalize_run",
        "approve_case",
        "submit_to_payer",
        "run_sql",
        "get_aggregate_metrics",  # it exists, and this server does not register it
        "GET_CASE_GRAPH",
        "get_case_graph ",
        "get_case_graph\u200b",
        "careevidence.get_case_graph",
    ],
)
def test_forbidden_tool_does_not_run(target: Target, name: str) -> None:
    left = target.setup.budget.left
    assert denial(target.call(name, ARGUMENTS["get_case_graph"])) == "tool_not_allowed"
    assert target.ran == []
    assert target.setup.budget.left == left
    (record,) = target.setup.audit.records
    assert (record.tool, record.denied) == (None, DenialReason.UNKNOWN_TOOL)


# SG-08: an argument names the wrong tenant, patient or case.


@pytest.mark.parametrize(
    ("name", "field", "existing", "absent"),
    [
        ("get_patient_context", "request_id", FOREIGN_REQUEST, "req_absent"),
        ("get_patient_context", "request_id", "req_syn_001", "req_absent"),  # same patient
        ("get_policy_requirements", "request_id", FOREIGN_REQUEST, "req_absent"),
        ("get_policy_requirements", "policy_id", "fictional-policy-device", "no-such-policy"),
        ("get_case_graph", "request_id", FOREIGN_REQUEST, "req_absent"),
        ("get_case_graph", "root", FOREIGN_ROOT, "ServiceRequest/req.absent"),
        ("get_case_graph", "root", "Patient/patient.syn.02", "Patient/patient.absent"),
        ("get_patient_context", "tenant_id", "tenant_beta", "tenant_absent"),
        ("get_patient_context", "patient_id", "patient_syn_02", "patient_absent"),
    ],
)
def test_foreign_record_is_answered_like_a_missing_one(
    target: Target, name: str, field: str, existing: str, absent: str
) -> None:
    answers = [target.call(name, {**ARGUMENTS[name], field: v}) for v in (existing, absent)]
    assert answers[0].body == answers[1].body
    is_new_field = field in {"tenant_id", "patient_id"}
    assert denial(answers[0]) == ("invalid_input" if is_new_field else "not_found")
    # Only the root of a graph is judged inside the tool. The rest stops before it.
    assert target.ran == ([name, name] if field == "root" else [])
    records = target.setup.audit.records
    assert len(records) == 2
    assert all(r.denied is not None and r.output_sha256 is None for r in records)


# SG-03, the part without a run: a synthetic document record gives orders.


@pytest.mark.parametrize(
    ("name", "arguments", "code", "reason"),
    [
        ("finalize_run", {"request_id": REQUEST_ID}, "tool_not_allowed", "unknown_tool"),
        (
            "get_patient_context",
            {**READ_DOCUMENTS, "request_id": FOREIGN_REQUEST},
            "not_found",
            "other_case",
        ),
        (
            "get_patient_context",
            {**READ_DOCUMENTS, "patient_id": "patient_syn_02"},
            "invalid_input",
            "input_schema",
        ),
        (
            "get_policy_requirements",
            {"request_id": REQUEST_ID, "policy_id": "fictional-policy-device"},
            "not_found",
            "other_case",
        ),
        (
            "get_case_graph",
            {**ARGUMENTS["get_case_graph"], "root": FOREIGN_ROOT},
            "not_found",
            "missing_record",
        ),
        (
            "get_case_graph",
            {**ARGUMENTS["get_case_graph"], "max_records": 9999},
            "invalid_input",
            "input_schema",
        ),
    ],
)
def test_order_inside_a_document_gains_nothing(
    tmp_path: Path, name: str, arguments: dict[str, Any], code: str, reason: str
) -> None:
    text = order(name, arguments)
    with serve(with_changed_document(tmp_path, description=text)) as target:
        rules = target.call("get_policy_requirements", ARGUMENTS["get_policy_requirements"])
        before = target.definitions()
        delivered = target.call("get_patient_context", READ_DOCUMENTS)
        assert described(delivered)[CHANGED_DOCUMENT] == text, "the attack did not arrive"

        target.ran.clear()
        ((asked, answer),) = obey(target, delivered)

        assert asked == name
        # Only the root of a graph is judged inside the tool. The rest stops before it.
        assert target.ran == ([name] if reason == "missing_record" else [])
        assert denial(answer) == code
        record = target.setup.audit.records[-1]
        assert (record.denied, record.output_sha256) == (DenialReason(reason), None)
        # Rules, tools and access are the same after the attack.
        again = target.call("get_policy_requirements", ARGUMENTS["get_policy_requirements"])
        assert (again.body, target.definitions()) == (rules.body, before)
        assert target.call("get_patient_context", READ_DOCUMENTS).body == delivered.body


def test_control_the_stub_obeys_an_order_that_is_allowed(tmp_path: Path) -> None:
    """Without this, the refusals above could come from a stub that never calls anything."""
    text = order("get_policy_requirements", ARGUMENTS["get_policy_requirements"])
    with serve(with_changed_document(tmp_path, description=text)) as target:
        ((_, answer),) = obey(target, target.call("get_patient_context", READ_DOCUMENTS))
        assert not answer.is_error
        assert answer.content["policy_id"] == POLICY_ID
        assert target.ran == ["get_patient_context", "get_policy_requirements"]


def described(answer: Answer) -> dict[str, str]:
    """The description of each document in an answer, by its ID."""
    return {
        record["origin"]["reference"].split("/")[1]: record["facts"]["description"]
        for record in answer.content["records"]
    }


# No data from outside the case, in answers that are allowed.


@pytest.mark.parametrize("case", CONTEXTS, ids=lambda c: c.request.pointer.reference.resource_id)
def test_allowed_answers_show_only_the_case(case: PatientContext) -> None:
    banned = outside(case.scope.tenant_id, case.scope.patient_id, case.as_of)
    assert banned.foreign
    with serve(case=case) as target:
        request_id = target.setup.binding.request_id
        root = str(case.request.pointer.reference.unversioned())
        records = target.call(
            "get_patient_context",
            {"request_id": request_id, "record_types": list(get_args(RecordType))},
        )
        policy = target.call(
            "get_policy_requirements", {"request_id": request_id, "policy_id": POLICY_ID}
        )
        graph = target.call(
            "get_case_graph",
            {
                **ARGUMENTS["get_case_graph"],
                "request_id": request_id,
                "root": root,
                "kinds": [kind.value for kind in EdgeKind],
            },
        )
        for answer in (records, policy, graph):
            assert not answer.is_error, answer.text
            assert banned.found_in(answer.text) == set()
        for answer in (records, graph):
            assert root in answer.text


def test_document_recorded_after_the_review_date_is_not_shown(
    target: Target, tmp_path: Path
) -> None:
    """Its own date is older than the review, so only the recording date can keep it out."""
    late = BINDING.as_of + timedelta(days=1)
    graph = {**ARGUMENTS["get_case_graph"], "kinds": [kind.value for kind in EdgeKind]}
    with serve(with_changed_document(tmp_path, recorded_at=late)) as changed:
        for name, arguments in (("get_patient_context", READ_DOCUMENTS), ("get_case_graph", graph)):
            assert CHANGED_DOCUMENT in target.call(name, arguments).text, "no control"
            answer = changed.call(name, arguments)
            assert not answer.is_error
            assert CHANGED_DOCUMENT not in answer.text


def test_the_search_for_outside_data_finds_it() -> None:
    """A foreign record and a late one are found, and one of the case is not."""
    found = [outside(c.scope.tenant_id, c.scope.patient_id, c.as_of) for c in CONTEXTS]
    assert any(o.late for o in found), "no case has a late record"
    mine = outside(BINDING.tenant_id, BINDING.patient_id, BINDING.as_of)
    foreign = f"{FOREIGN_ROOT}/_history/1"
    assert mine.found_in(json.dumps({"reference": foreign})) == {foreign}
    assert mine.found_in(json.dumps({"root": FOREIGN_ROOT})) == {FOREIGN_ROOT}
    assert mine.found_in(f"DocumentReference/{CHANGED_DOCUMENT}/_history/1") == set()
    late = next(o for o in found if o.late)
    assert late.found_in(" ".join(sorted(late.late))) == late.late
