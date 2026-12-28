"""Emitted logs are redacted and correlated, independently of test order."""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
import structlog

from careevidence.telemetry.logging import (
    configure_logging,
    get_correlation_id,
    get_logger,
    set_correlation_id,
)


@pytest.fixture(autouse=True)
def _restore_logging_state() -> Iterator[None]:
    previous = get_correlation_id()
    yield
    set_correlation_id(previous)
    structlog.reset_defaults()


@pytest.mark.security
def test_emitted_json_log_is_redacted_and_correlated(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="INFO", json_logs=True)
    set_correlation_id("corr-test-1")

    get_logger("test").info("contact reviewer@example.org", note="ssn=123-45-6789", attempts=2)

    output = capsys.readouterr().out
    assert "reviewer@example.org" not in output
    assert "123-45-6789" not in output
    record = json.loads(output)
    assert record["event"] == "contact [REDACTED_EMAIL]"
    assert "[REDACTED_SSN]" in record["note"]
    assert record["attempts"] == 2
    assert record["correlation_id"] == "corr-test-1"
