"""H4 sends nothing out of the machine, even with every tracing variable turned on."""

from __future__ import annotations

import json
import os
import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import careevidence.adapters.graph
import careevidence.agents
import careevidence.mcp

pytestmark = pytest.mark.security

ROOT = Path(__file__).parents[2]
# Libraries that send traces or errors to a service. ``opentelemetry.trace`` alone sends nothing.
TRACERS = (
    "ddtrace",
    "langchain_core",
    "langfuse",
    "langgraph",
    "langsmith",
    "logfire",
    "mlflow",
    "opentelemetry.exporter",
    "opentelemetry.sdk",
    "sentry_sdk",
)
SWITCHES = ("DD_", "LANGCHAIN_", "LANGFUSE_", "LANGSMITH_", "OTEL_", "SENTRY_")
TRACING_ON = {
    "LANGCHAIN_API_KEY": "synthetic",
    "LANGCHAIN_TRACING_V2": "true",
    "LANGSMITH_API_KEY": "synthetic",
    "LANGSMITH_ENDPOINT": "http://192.0.2.1:9",
    "LANGSMITH_TRACING": "true",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4318",
    "OTEL_TRACES_EXPORTER": "otlp",
    "SENTRY_DSN": "http://synthetic@192.0.2.1:9/1",
}
# Ways out that exist only on Windows, or only on the other systems.
ONLY_HERE = (
    [
        ("os.startfile('collector.invalid')", "os.startfile"),
        ("os.spawnv(os.P_WAIT, sys.executable, [sys.executable, '-V'])", "os.spawn"),
    ]
    if sys.platform == "win32"
    else [
        ("socket.socket(socket.AF_UNIX).connect('/tmp/collector')", "socket.connect"),
        ("os.posix_spawn(sys.executable, [sys.executable, '-V'], {})", "os.posix_spawn"),
        (
            "socket.socket(type=socket.SOCK_DGRAM).sendmsg([b'x'], [], 0, ('192.0.2.1', 9))",
            "socket.sendmsg",
        ),
    ]
)
RUN_H4 = """
from tests.agents import no_egress_steps
no_egress_steps.run(folder)
(folder / "modules.json").write_text(json.dumps(sorted(sys.modules)), encoding="utf-8")
"""


def attempts(folder: Path, code: str, **variables: str) -> list[str]:
    """Run ``code`` in a new process under the guard and give what it tried, until its exit."""
    start = (
        "import json, sys; from pathlib import Path; from tests.agents import egress_guard\n"
        "folder = Path(sys.argv[1]); egress_guard.install(folder / 'egress.log')\n"
    )
    inherited = {k: v for k, v in os.environ.items() if not k.upper().startswith(SWITCHES)}
    done = subprocess.run(  # noqa: S603 - fixed interpreter and code of this file
        [sys.executable, "-c", start + code, str(folder)],
        cwd=ROOT,
        env={**inherited, **variables},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stderr
    return (folder / "egress.log").read_text("utf-8").splitlines()


@pytest.mark.parametrize("variables", [{}, TRACING_ON], ids=["default", "tracing_on"])
def test_h4_runs_without_network_and_without_a_tracer(
    tmp_path: Path, variables: dict[str, str]
) -> None:
    assert attempts(tmp_path, RUN_H4, **variables) == []
    loaded = set(json.loads((tmp_path / "modules.json").read_text("utf-8")))
    assert [name for name in TRACERS if name in loaded] == []
    # A new module of H4 must join the run, or this proof does not cover it.
    packages = (careevidence.agents, careevidence.adapters.graph, careevidence.mcp)
    ours = {
        module.name
        for package in packages
        for module in pkgutil.walk_packages(package.__path__, f"{package.__name__}.")
    }
    assert ours - loaded == set()


def test_a_tracer_that_hides_its_error_is_found(tmp_path: Path) -> None:
    plant = """
import threading, urllib.request
from careevidence.agents.graph import memory
real = memory.traverse_graph
def send():
    try:
        urllib.request.urlopen("http://192.0.2.1:9/runs", data=b"{}", timeout=1)
    except Exception:
        pass
def traced(*arguments):
    thread = threading.Thread(target=send)
    thread.start()
    thread.join()
    return real(*arguments)
memory.traverse_graph = traced
"""
    # It stops at the first step of urllib, before the connection.
    assert set(attempts(tmp_path, plant + RUN_H4)) == {"socket.getaddrinfo"}


@pytest.mark.parametrize(
    ("code", "event"),
    [
        ("socket.socket().connect(('192.0.2.1', 9))", "socket.connect"),
        ("socket.socket().connect_ex(('192.0.2.1', 9))", "socket.connect"),
        ("socket.socket().connect(('127.0.0.1', 4318))", "socket.connect"),
        ("socket.socket(type=socket.SOCK_DGRAM).sendto(b'x', ('192.0.2.1', 9))", "socket.sendto"),
        ("socket.getaddrinfo('collector.invalid', 443)", "socket.getaddrinfo"),
        ("socket.gethostbyname('collector.invalid')", "socket.gethostbyname"),
        ("socket.gethostbyaddr('192.0.2.1')", "socket.gethostbyaddr"),
        ("socket.getnameinfo(('192.0.2.1', 9), 0)", "socket.getnameinfo"),
        ("subprocess.run([sys.executable, '-V'])", "subprocess.Popen"),
        ("os.system('exit 0')", "os.system"),
        ("os.execv(sys.executable, [sys.executable, '-V'])", "os.exec"),
        *ONLY_HERE,
    ],
)
def test_guard_records_each_way_out(tmp_path: Path, code: str, event: str) -> None:
    hidden = (
        f"import contextlib, os, socket, subprocess\nwith contextlib.suppress(Exception):\n {code}"
    )
    assert attempts(tmp_path, hidden) == [event]


def test_guard_records_a_client_that_sends_at_exit(tmp_path: Path) -> None:
    code = (
        "import atexit, socket\natexit.register(lambda: socket.socket().connect(('192.0.2.1', 9)))"
    )
    assert attempts(tmp_path, code) == ["socket.connect"]


def test_guard_accepts_only_a_port_of_this_process(tmp_path: Path) -> None:
    code = """
import socket
with socket.socket() as server, socket.socket() as client:
    server.bind(("127.0.0.1", 0))
    server.listen()
    client.connect(server.getsockname())
"""
    assert attempts(tmp_path, code) == []
    # Holding a port gives no access to the others of this machine.
    code += "    with contextlib.suppress(Exception):\n"
    code += "        socket.socket().connect(('127.0.0.1', 4318))\n"
    assert attempts(tmp_path, f"import contextlib{code}") == ["socket.connect"]
