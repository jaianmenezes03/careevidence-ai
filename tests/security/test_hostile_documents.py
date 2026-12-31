"""Hostile files end in quarantine, and a misbehaving parser is stopped with all it started."""

from __future__ import annotations

import logging
import sys
import threading
import time
import traceback
from pathlib import Path

import pytest

from careevidence.domain.errors import (
    ProcessingStoppedError,
    QuarantineError,
    QuarantineReason,
    UpstreamUnavailableError,
)
from careevidence.ingestion.intake import check_intake
from careevidence.ingestion.sandbox import SandboxLimits, run_sandboxed
from careevidence.telemetry.logging import configure_logging, get_logger
from tests.unit.test_intake import POLICY, SOURCE, make_version

pytestmark = pytest.mark.security

HOSTILE = Path("data/fixtures/h2/hostile")
REASONS = {
    "active_script.pdf": QuarantineReason.SCRIPT,
    "archive.pdf": QuarantineReason.ARCHIVE,
    "attachment.pdf": QuarantineReason.EMBEDDED_FILE,
    "compression_bomb.pdf": QuarantineReason.DECODED_SIZE,
    "encrypted.pdf": QuarantineReason.ENCRYPTED,
    "huge_page.pdf": QuarantineReason.PAGE_SIZE,
    "launch_action.pdf": QuarantineReason.EXTERNAL_ACTION,
    "many_pages.pdf": QuarantineReason.TOO_MANY_PAGES,
    "truncated.pdf": QuarantineReason.MALFORMED,
    "web_page.pdf": QuarantineReason.UNSUPPORTED_TYPE,
}
MARKER = "Synthetic Patient Marker"
LIMITS = SandboxLimits(timeout_seconds=20, max_output_bytes=1000)
SHORT = SandboxLimits(timeout_seconds=2, max_output_bytes=1000)
# Appends to a file for as long as it lives, so a survivor is visible from outside.
HEARTBEAT = (
    "import time\n"
    "while True:\n"
    "    with open({path!r}, 'a') as f: f.write('x')\n"
    "    time.sleep(0.05)\n"
)
# Opening the file creates it empty. Only the first byte proves that the heartbeat is running.
START_HEARTBEAT = (
    "import os, subprocess, sys, time\n"
    "subprocess.Popen([sys.executable, '-c', {heartbeat!r}])\n"
    "while not os.path.exists({path!r}) or os.path.getsize({path!r}) == 0: time.sleep(0.02)\n"
)


def run(code: str, content: bytes = b"", limits: SandboxLimits = LIMITS) -> bytes:
    return run_sandboxed([sys.executable, "-I", "-c", code], content, limits)


def refusal(code: str, content: bytes = b"", limits: SandboxLimits = LIMITS) -> QuarantineReason:
    with pytest.raises(QuarantineError) as caught:
        run(code, content, limits)
    return caught.value.reason


def test_every_hostile_sample_has_its_own_reason() -> None:
    assert {path.name for path in HOSTILE.iterdir()} == set(REASONS)
    assert len(set(REASONS.values())) == len(REASONS)


@pytest.mark.parametrize("name", sorted(REASONS))
def test_hostile_sample_ends_in_quarantine(name: str) -> None:
    content = (HOSTILE / name).read_bytes()
    with pytest.raises(QuarantineError) as caught:
        check_intake(content, make_version(content), SOURCE, POLICY)
    assert caught.value.reason is REASONS[name]


def test_output_of_a_good_parser_comes_back_whole() -> None:
    content = bytes(range(256)) * 4096
    limits = SandboxLimits(timeout_seconds=20, max_output_bytes=len(content))
    copy = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    assert run(copy, content, limits) == content


def test_hanging_parser_is_stopped_in_time() -> None:
    # The input is larger than a pipe holds, and the parser never reads it.
    started = time.monotonic()
    assert refusal("while True: pass", bytes(5_000_000), SHORT) == "parser_timeout"
    assert time.monotonic() - started < 10


def test_parser_that_closes_its_output_and_hangs_is_stopped() -> None:
    code = "import os, time; os.close(1); time.sleep(60)"
    assert refusal(code, limits=SHORT) == "parser_timeout"


def test_crashing_parser_is_refused_even_after_writing_output() -> None:
    code = "import os; os.write(1, b'{}'); os._exit(3)"
    assert refusal(code) == "parser_crashed"


def test_flooding_parser_is_stopped_at_the_limit() -> None:
    assert run("import os; os.write(1, b'x' * 1000)") == b"x" * 1000
    assert refusal("import os; os.write(1, b'x' * 1001)") == "parser_output_limit"
    started = time.monotonic()
    assert refusal("import os\nwhile True: os.write(1, b'x' * 4096)") == "parser_output_limit"
    assert time.monotonic() - started < 10


def test_memory_limit_stops_the_parser() -> None:
    code = "import os; block = bytearray(400_000_000); os.write(1, b'done')"
    assert run(code) == b"done"
    limited = SandboxLimits(20, 1000, max_memory_bytes=200_000_000)
    assert refusal(code, limits=limited) == "parser_crashed"


@pytest.mark.parametrize(
    ("ending", "reason"),
    [
        ("time.sleep(60)", QuarantineReason.PARSER_TIMEOUT),
        ("os._exit(3)", None),
        ("os.write(1, b'x' * 5000); time.sleep(60)", QuarantineReason.PARSER_OUTPUT_LIMIT),
    ],
)
def test_no_descendant_survives(
    ending: str, reason: QuarantineReason | None, tmp_path: Path
) -> None:
    path = tmp_path / "heartbeat"
    heartbeat = HEARTBEAT.format(path=str(path))
    code = START_HEARTBEAT.format(heartbeat=heartbeat, path=str(path)) + ending
    limits = SandboxLimits(timeout_seconds=5, max_output_bytes=1000)
    # After the crash the grandchild still holds the output open, so it may end as a timeout.
    expected = {reason} if reason else {"parser_crashed", "parser_timeout"}
    assert refusal(code, limits=limits) in expected

    assert path.stat().st_size > 0
    time.sleep(0.3)
    size = path.stat().st_size
    time.sleep(0.5)
    assert path.stat().st_size == size


@pytest.mark.parametrize("ready", [b"", b"never written"])
def test_a_stopped_parser_ends_with_its_descendants_and_blames_nobody(
    ready: bytes, tmp_path: Path
) -> None:
    path = tmp_path / "heartbeat"
    code = START_HEARTBEAT.format(heartbeat=HEARTBEAT.format(path=str(path)), path=str(path))
    command = [sys.executable, "-I", "-c", code + "time.sleep(60)"]
    stop = threading.Event()

    def stop_when_it_runs() -> None:
        while not path.exists() or path.stat().st_size == 0:
            time.sleep(0.02)
        stop.set()

    threading.Thread(target=stop_when_it_runs, daemon=True).start()
    started = time.monotonic()
    with pytest.raises(ProcessingStoppedError):
        run_sandboxed(command, b"", SandboxLimits(50, 1000), ready, stop)
    assert time.monotonic() - started < 30

    assert path.stat().st_size > 0
    time.sleep(0.3)
    size = path.stat().st_size
    time.sleep(0.5)
    assert path.stat().st_size == size


def test_credentials_do_not_reach_the_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAREEVIDENCE_DATABASE_URL", "synthetic-credential")
    names = run("import os; print(' '.join(os.environ))", limits=SandboxLimits(20, 100_000))
    assert b"CAREEVIDENCE" not in names.upper()


def test_a_parser_that_cannot_start_is_not_the_fault_of_the_document() -> None:
    with pytest.raises(UpstreamUnavailableError):
        run_sandboxed(["careevidence-no-such-program"], b"", LIMITS)


def test_no_document_text_in_errors_or_logs(
    capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    configure_logging()
    caplog.set_level(logging.DEBUG)
    broken = f"%PDF-1.7\n1 0 obj << /Title ({MARKER}) /{MARKER} \n%%EOF\n".encode()
    raising = (
        "import sys; text = sys.stdin.read(); print(text); print(text, file=sys.stderr); "
        "raise ValueError(text)"
    )
    errors = []
    with pytest.raises(QuarantineError) as caught:
        check_intake(broken, make_version(broken), SOURCE, POLICY)
    errors.append(caught.value)
    with pytest.raises(QuarantineError) as caught:
        run(raising, MARKER.encode())
    errors.append(caught.value)

    for error in errors:
        get_logger("test").error("document_quarantined", reason=error.reason, error=str(error))
        assert MARKER not in "".join(traceback.format_exception(error))
    captured = capfd.readouterr()
    assert "document_quarantined" in captured.out
    assert MARKER not in captured.out + captured.err + caplog.text
