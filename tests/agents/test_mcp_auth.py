"""Authentication over real local HTTP. No tool runs without a valid token for this server."""

from __future__ import annotations

import base64
import json
import logging
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from typing import Any

import anyio
import pytest
import structlog
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from starlette.applications import Starlette

from careevidence.adapters.config import Environment, Settings
from careevidence.agents.policy.ports import Subject, ToolDeniedError
from careevidence.domain.errors import NotFoundError, ValidationError
from careevidence.mcp import __main__ as program
from careevidence.mcp import local
from careevidence.mcp.auth import SignedTokenVerifier, TokenRules
from careevidence.mcp.local import FileActorDirectory, FileAuditSink, route_library_logs
from careevidence.mcp.server import HOST, MAX_BODY_BYTES, _actor_id, server_url
from tests.agents.mcp_support import (
    ISSUER,
    call,
    code_of,
    post,
    public_pem,
    running,
    serving,
    signing_key,
    token,
)
from tests.agents.tool_support import ARGUMENTS, BINDING, REVIEWER, Setup, actor

pytestmark = pytest.mark.security

NAME = "get_patient_context"


@pytest.fixture(scope="module")
def shared() -> Iterator[tuple[int, Setup]]:
    setup = Setup()
    with running(setup) as port:
        yield port, setup


@pytest.fixture
def server(shared: tuple[int, Setup]) -> tuple[int, Setup]:
    port, setup = shared
    setup.audit.records.clear()
    setup.directory.actor = REVIEWER
    return port, setup


def unsigned(port: int) -> str:
    _, body, _ = token(port).split(".")
    header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    return f"{header}.{body}."


def signed_with_the_public_key(port: int) -> str:
    """The classic confusion: the public key used as the secret of a symmetric algorithm."""
    import hashlib
    import hmac

    _, body, _ = token(port).split(".")
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    digest = hmac.new(public_pem(), f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{base64.urlsafe_b64encode(digest).rstrip(b'=').decode()}"


NOW = int(time.time())
BAD_TOKENS: dict[str, Any] = {
    "not a token": lambda port: "abc",
    "unsigned": unsigned,
    "public key as secret": signed_with_the_public_key,
    "another key": lambda port: token(port, key=signing_key("other")),
    "another algorithm": lambda port: token(
        port, key=rsa.generate_private_key(65537, 2048), algorithm="RS256"
    ),
    "expired": lambda port: token(port, exp=NOW - 10),
    "not valid yet": lambda port: token(port, nbf=NOW + 3600),
    "no issue date": lambda port: token(port, iat=None),
    "no expiry": lambda port: token(port, exp=None),
    "another issuer": lambda port: token(port, iss="https://other.example"),
    "no issuer": lambda port: token(port, iss=None),
    "another audience": lambda port: token(port, aud="http://127.0.0.1:1/mcp"),
    "no audience": lambda port: token(port, aud=None),
    "no subject": lambda port: token(port, sub=None),
    "subject that is not an ID": lambda port: token(port, sub="reviewer/../admin"),
}


@pytest.mark.parametrize("kind", BAD_TOKENS)
def test_bad_token_runs_no_tool(server: tuple[int, Setup], kind: str) -> None:
    port, setup = server
    bearer = {"authorization": f"Bearer {BAD_TOKENS[kind](port)}"}
    response = post(port, NAME, ARGUMENTS[NAME], **bearer)
    assert response.status_code == 401
    assert response.json() == {
        "error": "invalid_token",
        "error_description": "Authentication required",
    }
    assert setup.audit.records == []


def test_verifier_refuses_an_expired_token_by_itself() -> None:
    """The SDK checks the expiry too, so the HTTP test cannot tell who refused."""
    port = 1
    verifier = SignedTokenVerifier(TokenRules(ISSUER, server_url(port), public_pem()))
    assert anyio.run(verifier.verify_token, token(port, exp=NOW - 10)) is None
    later = NOW + 300
    accepted = anyio.run(verifier.verify_token, token(port, exp=later))
    assert accepted is not None
    assert (accepted.expires_at, accepted.resource) == (later, server_url(port))


def test_request_without_an_authenticated_caller_is_denied() -> None:
    nobody: Any = SimpleNamespace(request=None)
    anonymous: Any = SimpleNamespace(request=SimpleNamespace(scope={}))
    for context in (nobody, anonymous):
        with pytest.raises(ToolDeniedError) as caught:
            _actor_id(context)
        assert caught.value.code == "tool_not_allowed"


def test_missing_token_runs_no_tool(server: tuple[int, Setup]) -> None:
    port, setup = server
    assert post(port, NAME, ARGUMENTS[NAME]).status_code == 401
    basic = post(port, NAME, ARGUMENTS[NAME], authorization="Basic cmV2aWV3ZXI6eA==")
    assert basic.status_code == 401
    assert setup.audit.records == []


def test_valid_token_works_with_the_same_raw_request(server: tuple[int, Setup]) -> None:
    """Without this, the refusals above could come from a malformed request."""
    port, setup = server
    response = post(port, NAME, ARGUMENTS[NAME], authorization=f"Bearer {token(port)}")
    assert response.status_code == 200
    assert response.json()["result"]["structuredContent"]["records"]
    assert [record.actor_id for record in setup.audit.records] == ["reviewer"]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"assigned_patient_ids": frozenset({"patient_syn_99"})}, "not_found"),
        ({"assigned_patient_ids": frozenset()}, "not_found"),
        ({"roles": frozenset()}, "tool_not_allowed"),
    ],
)
def test_valid_token_gives_no_permission(
    server: tuple[int, Setup], change: dict[str, Any], code: str
) -> None:
    port, setup = server
    setup.directory.actor = actor(**change)
    claims = {"roles": ["admin"], "assigned_patient_ids": [BINDING.patient_id], "scope": "admin"}
    assert code_of(call(port, token(port, **claims), NAME, ARGUMENTS[NAME])) == code


def test_unknown_subject_is_denied(server: tuple[int, Setup]) -> None:
    port, setup = server
    setup.directory.actor = None
    assert code_of(call(port, token(port, sub="stranger"), NAME, ARGUMENTS[NAME])) == (
        "tool_not_allowed"
    )
    assert setup.audit.records[-1].actor_id == "stranger"


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"host": "evil.example"}, 421),
        ({"host": "127.0.0.1:1"}, 421),
        ({"host": "localhost"}, 421),
        ({"origin": "http://evil.example"}, 403),
        ({"origin": "http://localhost:3000"}, 403),
        ({"origin": "null"}, 403),
    ],
)
def test_foreign_host_or_origin_is_refused_even_with_a_valid_token(
    server: tuple[int, Setup], headers: dict[str, str], status: int
) -> None:
    port, setup = server
    bearer = f"Bearer {token(port)}"
    response = post(port, NAME, ARGUMENTS[NAME], authorization=bearer, **headers)
    assert response.status_code == status
    assert setup.audit.records == []


def test_large_body_is_refused(server: tuple[int, Setup]) -> None:
    port, setup = server
    bearer = f"Bearer {token(port)}"
    response = post(port, NAME, {"request_id": "x" * MAX_BODY_BYTES}, authorization=bearer)
    assert response.status_code == 413
    assert setup.audit.records == []


@pytest.mark.parametrize(
    "pem",
    [
        b"not a key",
        public_pem(rsa.generate_private_key(65537, 2048)),
        public_pem(ec.generate_private_key(ec.SECP384R1())),
    ],
)
def test_server_does_not_start_with_the_wrong_kind_of_key(pem: bytes) -> None:
    with pytest.raises(ValidationError):
        SignedTokenVerifier(TokenRules(ISSUER, "http://127.0.0.1:1/mcp", pem))


@pytest.fixture
def arguments(tmp_path: Path) -> list[str]:
    root = Path(__file__).parents[2]
    (tmp_path / "key.pem").write_bytes(public_pem())
    person = {
        "tenant_id": BINDING.tenant_id,
        "actor_id": "reviewer",
        "roles": ["reviewer"],
        "assigned_patient_ids": [BINDING.patient_id],
    }
    (tmp_path / "actors.json").write_text(json.dumps([person]), encoding="utf-8")
    options = {
        "tenant": BINDING.tenant_id,
        "patient": BINDING.patient_id,
        "request": BINDING.request_id,
        "policy": BINDING.policy_id,
        "issuer": ISSUER,
        "as-of": BINDING.as_of.isoformat(),
        "public-key": tmp_path / "key.pem",
        "directory": tmp_path / "actors.json",
        "audit-file": tmp_path / "audit.jsonl",
        "fhir-dir": root / "data" / "fixtures" / "h1" / "fhir",
        "policy-dir": root / "data" / "policies",
        "port": 8799,
    }
    return [part for name, value in options.items() for part in (f"--{name}", str(value))]


@pytest.fixture
def library_loggers() -> Iterator[None]:
    """Give the loggers of the libraries back as they were."""
    loggers = [logging.getLogger(name) for name in ("mcp", "uvicorn")]
    before = [(log.handlers, log.level, log.propagate) for log in loggers]
    yield
    for log, (handlers, level, propagate) in zip(loggers, before, strict=True):
        log.handlers, log.propagate = handlers, propagate
        log.setLevel(level)


@pytest.mark.usefixtures("library_loggers")
def test_library_logs_keep_no_values_and_no_traceback() -> None:
    route_library_logs()
    with structlog.testing.capture_logs() as logs:
        try:
            raise RuntimeError("password=hunter2 for Maria")
        except RuntimeError as error:
            logging.getLogger("mcp.server.runner").exception("handler for %r raised", "Maria")
            logging.getLogger("uvicorn.other").error(error)
        logging.getLogger("mcp.server.runner").info("Maria")
    assert [(entry["message"], entry["error_type"]) for entry in logs] == [
        ("handler for %r raised", "RuntimeError"),
        ("RuntimeError", None),
    ]
    assert "Maria" not in str(logs)


@pytest.mark.usefixtures("library_loggers")
def test_library_logs_do_not_reach_the_root_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    printed: list[logging.LogRecord] = []
    root = logging.Handler()
    monkeypatch.setattr(root, "emit", printed.append)
    monkeypatch.setattr(logging.getLogger(), "handlers", [root])
    route_library_logs()
    with structlog.testing.capture_logs() as logs:
        # Not "uvicorn.error": the test server sets its level.
        for name in ("mcp.server.runner", "uvicorn.other"):
            logging.getLogger(name).error("fixed text")
    assert len(logs) == 2
    assert printed == []


@pytest.mark.usefixtures("library_loggers")
def test_program_listens_only_on_loopback(
    arguments: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[dict[str, Any]] = []
    monkeypatch.setattr(program, "configure_logging", lambda **_: None)
    monkeypatch.setattr(program.uvicorn, "run", lambda app, **options: started.append(options))
    program.main(arguments)
    (options,) = started
    assert (options["host"], options["port"]) == ("127.0.0.1", 8799)
    assert options["log_config"] is None  # its default writes tracebacks without our rules
    assert options["access_log"] is False
    assert not any(logging.getLogger(name).propagate for name in ("mcp", "uvicorn"))
    assert HOST == "127.0.0.1"
    with pytest.raises(SystemExit):
        program.main([*arguments, "--host", "0.0.0.0"])  # noqa: S104 - it must be refused


def test_program_serves_the_bound_case_until_its_budget_ends(
    arguments: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "RUN_BUDGET", replace(program.RUN_BUDGET, calls=1))

    def build(port: int) -> Starlette:
        options = program._parser().parse_args([*arguments, "--port", str(port)])
        return program.build_local_app(options, Settings(env=Environment.TEST))

    with serving(build) as port:
        assert not call(port, token(port), NAME, ARGUMENTS[NAME]).is_error
        assert code_of(call(port, token(port), NAME, ARGUMENTS[NAME])) == "budget_exhausted"
    rows = [json.loads(line) for line in (tmp_path / "audit.jsonl").read_text("utf-8").splitlines()]
    assert [(row["tenant_id"], row["actor_id"], row["denied"]) for row in rows] == [
        (BINDING.tenant_id, "reviewer", None),
        (BINDING.tenant_id, "reviewer", "budget"),
    ]


@pytest.mark.parametrize("env", [Environment.STAGING, Environment.PUBLIC])
def test_program_refuses_other_environments(arguments: list[str], env: Environment) -> None:
    options = program._parser().parse_args(arguments)
    settings = Settings(env=env, enable_dev_identity=False)
    with pytest.raises(ValidationError):
        program.build_local_app(options, settings)


@pytest.mark.parametrize(("option", "value"), [("--request", "req_absent"), ("--policy", "none")])
def test_program_refuses_a_case_or_policy_that_does_not_exist(
    arguments: list[str], option: str, value: str
) -> None:
    options = program._parser().parse_args([*arguments, option, value])
    with pytest.raises(NotFoundError):
        program.build_local_app(options, Settings(env=Environment.TEST))


def test_audit_file_keeps_every_decision_and_a_failure_stops_the_data(tmp_path: Path) -> None:
    setup = Setup()
    path = tmp_path / "audit.jsonl"
    setup.audit.write = FileAuditSink(path).write  # type: ignore[method-assign]
    result = setup.call(NAME)
    with pytest.raises(ToolDeniedError):
        setup.call("search_evidence")
    allowed, refused = map(json.loads, path.read_text("utf-8").splitlines())
    assert (allowed["tool"], allowed["denied"]) == (NAME, None)
    assert allowed["byte_count"] == len(result.content.encode())
    assert (refused["tool"], refused["denied"]) == (None, "unknown_tool")
    setup.audit.write = FileAuditSink(tmp_path).write  # type: ignore[method-assign]
    with pytest.raises(ToolDeniedError) as caught:
        setup.call(NAME)
    assert caught.value.code == "unavailable"


def test_audit_line_is_on_disk_before_the_data_and_never_mixed_with_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced: list[int] = []
    monkeypatch.setattr(local.os, "fsync", synced.append)
    setup = Setup()
    setup.call(NAME)
    (record,) = setup.audit.records
    sink = FileAuditSink(tmp_path / "audit.jsonl")
    sink.write(record)
    assert len(synced) == 1
    other = Thread(target=sink.write, args=(record,), daemon=True)
    with sink._lock:
        other.start()
        other.join(0.1)
        assert other.is_alive()
    other.join(10)
    assert not other.is_alive()
    assert len(synced) == 2


def test_directory_file_is_read_again_and_must_be_valid(tmp_path: Path) -> None:
    path = tmp_path / "actors.json"
    person = {
        "tenant_id": "tenant_one",
        "actor_id": "reviewer",
        "roles": ["reviewer"],
        "assigned_patient_ids": ["patient_1"],
    }
    path.write_text(json.dumps([person]), encoding="utf-8")
    directory = FileActorDirectory(path)
    subject = Subject("tenant_one", "reviewer")
    found = directory.find(subject)
    assert found is not None
    assert found.can_access_patient("tenant_one", "patient_1")
    assert directory.find(Subject("tenant_two", "reviewer")) is None
    path.write_text("[]", encoding="utf-8")
    assert directory.find(subject) is None
    for text in ("{", json.dumps([person, person]), json.dumps([{**person, "admin": True}])):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ValidationError):
            directory.find(subject)
        with pytest.raises(ValidationError):  # and a server does not start with it
            FileActorDirectory(path)
