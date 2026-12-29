"""The MCP path gives what the gateway gives: the same tools, answers and denials."""

from __future__ import annotations

import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import Any

import grimp
import mcp_types as types
import pytest
from mcp.client.client import Client

from careevidence.agents.policy.ports import ToolDeniedError
from careevidence.mcp.server import _build_server
from tests.agents.mcp_support import call, code_of, running, token, with_client
from tests.agents.test_tool_gateway import EchoOutput, FakeTool
from tests.agents.tool_support import ARGUMENTS, BINDING, REQUEST_ID, Setup


@pytest.fixture(scope="module")
def server() -> Iterator[tuple[int, Setup]]:
    setup = Setup()
    with running(setup) as port:
        yield port, setup


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_published_tools_are_the_registered_ones(server: tuple[int, Setup], mode: str) -> None:
    port, setup = server

    async def look(client: Client) -> tuple[types.ListToolsResult, types.ServerCapabilities]:
        return await client.list_tools(), client.server_capabilities

    listed, capabilities = with_client(port, token(port), look, mode)
    assert {t.name: (t.description, t.input_schema, t.output_schema) for t in listed.tools} == {
        d.name: (d.description, d.input_schema, d.output_schema) for d in setup.gateway.definitions
    }
    for tool in listed.tools:
        assert tool.annotations is not None
        assert (tool.annotations.read_only_hint, tool.annotations.open_world_hint) == (True, False)
    assert capabilities.tools is not None
    assert (capabilities.resources, capabilities.prompts, capabilities.completions) == (None,) * 3


@pytest.mark.parametrize("name", ARGUMENTS)
def test_same_answer_and_same_audit(server: tuple[int, Setup], name: str) -> None:
    port, setup = server
    direct = setup.call(name)
    expected = setup.audit.records[-1]
    result = call(port, token(port), name, ARGUMENTS[name])
    assert not result.is_error
    assert result.structured_content == json.loads(direct.content)
    (block,) = result.content
    assert isinstance(block, types.TextContent)
    assert block.text == direct.content
    assert setup.audit.records[-1] == expected


@pytest.mark.security
@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("search_evidence", {}),
        ("Maria Silva", {}),
        ("get_patient_context", {"request_id": "req_absent"}),
        ("get_patient_context", {"tenant_id": "tenant_beta"}),
        ("get_patient_context", {"record_types": []}),
        ("get_case_graph", {"max_records": 1}),
        ("get_case_graph", {"max_depth": 99}),
        ("get_policy_requirements", {"policy_id": "no-such-policy"}),
    ],
)
def test_same_denial_and_same_audit(
    server: tuple[int, Setup], name: str, change: dict[str, Any]
) -> None:
    port, setup = server
    arguments = {**ARGUMENTS.get(name, {}), **change}
    with pytest.raises(ToolDeniedError) as direct:
        setup.call(name, **arguments)
    expected = setup.audit.records[-1]
    assert code_of(call(port, token(port), name, arguments)) == direct.value.code
    assert setup.audit.records[-1] == expected


@pytest.mark.security
def test_internal_errors_show_no_detail(capfd: pytest.CaptureFixture[str]) -> None:
    def fail() -> EchoOutput:
        raise RuntimeError("password=hunter2 for Maria")

    setup = Setup(tools=[FakeTool(fail)])
    with running(setup) as port:
        result = call(port, token(port), "fake", {"request_id": REQUEST_ID})
        assert code_of(result) == "unavailable"

        def broken(*_: object, **__: object) -> None:
            raise RuntimeError("password=hunter2 for Maria")

        setup.gateway.call = broken  # type: ignore[method-assign]
        assert code_of(call(port, token(port), "fake", {})) == "unavailable"
    printed = capfd.readouterr()
    assert "hunter2" not in printed.out + printed.err


def test_slow_tool_does_not_stop_the_server() -> None:
    started, finish = Event(), Event()

    def slow() -> EchoOutput:
        started.set()
        assert finish.wait(20)
        return EchoOutput(items=())

    setup = Setup(tools=[FakeTool(slow)])
    with running(setup) as port, ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(call, port, token(port), "fake", {"request_id": REQUEST_ID})
        try:
            assert started.wait(20)
            assert code_of(call(port, token(port), "unknown", {})) == "tool_not_allowed"
            assert not waiting.done()
        finally:
            finish.set()
        assert not waiting.result(20).is_error


@pytest.mark.security
def test_sdk_tracing_is_off() -> None:
    """It would write the tool name sent by the model into spans."""
    assert _build_server(Setup().gateway, BINDING.tenant_id).middleware == []


def test_only_the_adapter_imports_the_sdk() -> None:
    graph = grimp.build_graph("careevidence", include_external_packages=True, cache_dir=None)
    users = {
        m for name in ("mcp", "mcp_types") for m in graph.find_modules_that_directly_import(name)
    }
    assert users
    assert all(name.startswith("careevidence.mcp.") for name in users)
