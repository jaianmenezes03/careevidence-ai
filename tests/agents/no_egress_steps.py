"""Every part of H4 on synthetic records. ``test_no_egress.py`` runs it under the guard."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import anyio
import httpx2
import mcp_types as types
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import Engine, insert
from starlette.applications import Starlette

from careevidence.adapters.aggregates import SqlAggregateReader
from careevidence.adapters.audit import SqlAuditLog
from careevidence.adapters.config import Environment, Settings
from careevidence.adapters.db import case_table
from careevidence.adapters.fhir import build_fixture_reader
from careevidence.adapters.graph import SqlCaseGraphStore
from careevidence.adapters.memory import InMemoryCaseRepository, InMemoryRunRepository
from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.run_graph import ReadRunGraphUseCase
from careevidence.agents.policy.permissions import CASE_TOOLS, ReadRunPermissionsUseCase
from careevidence.agents.tools.aggregate_tool import GetAggregateMetrics
from careevidence.agents.tools.case_tools import build_case_tools
from careevidence.application.audit import AuditedReader
from careevidence.application.cases import GetRunUseCase
from careevidence.domain.entities import CaseRun, RunStatus, SyntheticCase
from careevidence.ingestion.policies import load_policy_registry
from careevidence.mcp import __main__ as program
from careevidence.mcp.server import server_url
from tests.agents import graph_comparison
from tests.agents.mcp_support import ISSUER, public_pem, token
from tests.agents.test_graph_sql import open_database, save
from tests.agents.tool_support import ARGUMENTS, BINDING, CASE, REVIEWER, SUBJECT, Clock, Setup

DATA = Path(__file__).parents[2] / "data"
FHIR = DATA / "fixtures" / "h1" / "fhir"
POLICIES = DATA / "policies"
PORT = 8799  # never opened: the client calls the app inside this process


def run(folder: Path) -> None:
    graph_comparison.main(["train"])
    engine = open_database(folder)
    try:
        save(engine, derive_case_graph(CASE))
        with engine.begin() as connection:
            row = {
                "case_id": "case_1",
                "tenant_id": BINDING.tenant_id,
                "patient_id": BINDING.patient_id,
                "service_request_ref": "ServiceRequest/r",
                "policy_family": "imaging",
                "created_at": BINDING.as_of,
            }
            connection.execute(insert(case_table).values(row))
        tools = build_case_tools(
            build_fixture_reader(FHIR), load_policy_registry(POLICIES), SqlCaseGraphStore(engine)
        )
        setup = Setup(tools=[*tools, GetAggregateMetrics(SqlAggregateReader(engine))])
        for name in ARGUMENTS:
            assert setup.call(name).content == Setup().call(name).content, name
        counted = setup.call(
            "get_aggregate_metrics",
            metric="cases_by_policy",
            created_from=None,
            created_before=None,
        )
        assert json.loads(counted.content)["groups"] == [{"name": "imaging", "count": 1}]
        read_run(engine)
    finally:
        engine.dispose()
    # uvloop and the default loop of Windows connect in C code, where the guard sees nothing.
    anyio.run(
        _call_every_tool,
        local_app(folder),
        backend_options={"loop_factory": asyncio.SelectorEventLoop},
    )
    audit = (folder / "audit.jsonl").read_text("utf-8").splitlines()
    assert [json.loads(line)["tool"] for line in audit] == list(ARGUMENTS)


def read_run(engine: Engine) -> None:
    """The graph and the permissions that the API serves for a run of this case."""
    case = SyntheticCase(
        "case_1",
        BINDING.tenant_id,
        BINDING.patient_id,
        BINDING.request_id,
        "imaging",
        BINDING.as_of,
    )
    run = CaseRun(
        run_id="run_1",
        case_id=case.case_id,
        tenant_id=case.tenant_id,
        actor_id=REVIEWER.actor_id,
        policy_id=BINDING.policy_id,
        as_of=BINDING.as_of,
        configuration_id="config_1",
        status=RunStatus.QUEUED,
        idempotency_key="key_1",
        request_fingerprint="fingerprint_1",
        created_at=BINDING.as_of,
    )
    reader = AuditedReader(SqlAuditLog(engine), Clock())
    graph = ReadRunGraphUseCase(build_fixture_reader(FHIR), reader).execute(REVIEWER, run, case)
    assert graph.links == derive_case_graph(CASE).edges
    runs = InMemoryRunRepository()
    runs.save(run)
    get_run = GetRunUseCase(InMemoryCaseRepository([case]), runs)
    permissions = ReadRunPermissionsUseCase(get_run, Clock()).execute(REVIEWER, run.run_id)
    allowed = [tool.definition for tool in permissions.tools if tool.denied is None]
    assert allowed == list(CASE_TOOLS)


def local_app(folder: Path) -> Starlette:
    """The app that ``python -m careevidence.mcp`` serves."""
    (folder / "key.pem").write_bytes(public_pem())
    person = {
        "tenant_id": BINDING.tenant_id,
        "actor_id": SUBJECT.actor_id,
        "roles": ["reviewer"],
        "assigned_patient_ids": [BINDING.patient_id],
    }
    (folder / "actors.json").write_text(json.dumps([person]), encoding="utf-8")
    options = {
        "tenant": BINDING.tenant_id,
        "patient": BINDING.patient_id,
        "request": BINDING.request_id,
        "policy": BINDING.policy_id,
        "issuer": ISSUER,
        "as-of": BINDING.as_of.isoformat(),
        "public-key": folder / "key.pem",
        "directory": folder / "actors.json",
        "audit-file": folder / "audit.jsonl",
        "fhir-dir": FHIR,
        "policy-dir": POLICIES,
        "port": PORT,
    }
    arguments = [part for name, value in options.items() for part in (f"--{name}", str(value))]
    return program.build_local_app(
        program._parser().parse_args(arguments), Settings(env=Environment.TEST)
    )


async def _call_every_tool(app: Starlette) -> None:
    headers = {"Authorization": f"Bearer {token(PORT)}"}
    transport = httpx2.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(headers=headers, transport=transport) as http,
        Client(streamable_http_client(server_url(PORT), http_client=http)) as client,
    ):
        for name, arguments in ARGUMENTS.items():
            result: types.CallToolResult = await client.call_tool(name, dict[str, Any](arguments))
            assert not result.is_error, name
