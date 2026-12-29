"""Start the MCP server for one synthetic case: ``python -m careevidence.mcp --help``."""

from __future__ import annotations

import argparse
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import uvicorn
from starlette.applications import Starlette

from careevidence.adapters.config import Environment, Settings
from careevidence.adapters.fhir import build_fixture_reader
from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.memory import InMemoryCaseGraphStore
from careevidence.agents.policy.budget import Budget, Usage
from careevidence.agents.policy.gateway import ToolGateway
from careevidence.agents.policy.ports import CaseBinding
from careevidence.agents.tools.case_tools import build_case_tools
from careevidence.domain.fhir import FhirScope
from careevidence.domain.validation import require
from careevidence.ingestion.policies import load_policy_registry
from careevidence.mcp.local import (
    FileActorDirectory,
    FileAuditSink,
    SystemClock,
    route_library_logs,
)
from careevidence.mcp.server import HOST, build_app
from careevidence.telemetry.logging import configure_logging

# One budget for the life of the process: restart the server for another run.
RUN_BUDGET = Usage(calls=50, records=1_000, bytes=4_194_304, seconds=180)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m careevidence.mcp", description=__doc__)
    for name in ("tenant", "patient", "request", "policy", "issuer"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--as-of", required=True, type=datetime.fromisoformat)
    parser.add_argument("--public-key", required=True, type=Path, help="P-256 key in PEM format")
    parser.add_argument("--directory", required=True, type=Path, help="JSON file with the actors")
    parser.add_argument("--audit-file", required=True, type=Path)
    parser.add_argument("--fhir-dir", type=Path, default=Path("data/fixtures/h1/fhir"))
    parser.add_argument("--policy-dir", type=Path, default=Path("data/policies"))
    parser.add_argument("--port", type=int, default=8765)
    return parser


def build_local_app(options: argparse.Namespace, settings: Settings) -> Starlette:
    """Bind one case. The actor and audit files are only acceptable on a developer machine."""
    require(
        settings.env in {Environment.LOCAL, Environment.TEST},
        "The local MCP server runs only in the local and test environments.",
    )
    binding = CaseBinding(
        options.tenant, options.patient, options.request, options.as_of, options.policy
    )
    reader = build_fixture_reader(options.fhir_dir)
    host = FhirScope("mcp_host", binding.tenant_id, binding.patient_id)
    case = reader.get_patient_context(host, binding.request_id, binding.as_of)
    policies = load_policy_registry(options.policy_dir)
    policies.get(binding.policy_id)
    gateway = ToolGateway(
        binding,
        build_case_tools(reader, policies, InMemoryCaseGraphStore([derive_case_graph(case)])),
        directory=FileActorDirectory(options.directory),
        audit=FileAuditSink(options.audit_file),
        budget=Budget(RUN_BUDGET),
        clock=SystemClock(),
        timer=time.monotonic,
    )
    return build_app(
        gateway,
        tenant_id=binding.tenant_id,
        port=options.port,
        issuer=options.issuer,
        public_key_pem=options.public_key.read_bytes(),
    )


def main(arguments: Sequence[str] | None = None) -> None:
    options = _parser().parse_args(arguments)
    settings = Settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    route_library_logs()
    app = build_local_app(options, settings)
    uvicorn.run(
        app,
        host=HOST,
        port=options.port,
        log_config=None,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
