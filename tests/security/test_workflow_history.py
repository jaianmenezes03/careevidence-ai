"""No document text, patient name or secret reaches the Temporal history (ADR-027)."""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from temporalio.api.failure.v1 import Failure
from temporalio.converter import DataConverter
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from careevidence.domain.errors import CareEvidenceError, UpstreamUnavailableError
from careevidence.telemetry.logging import configure_logging
from careevidence.workers.activities.execution import run_blocking
from tests.contract.workflow_history import document_lines, leaks, patient_names

pytestmark = pytest.mark.security

HISTORIES = Path("tests/fixtures/temporal")
DOCUMENT = Path("data/fixtures/h2/documents/tenant_alpha/patient_syn_02/labdoc_syn_02.v1.r1.pdf")
TEXT = "Hemoglobin 9.1 g/dL of Maria Silva"


def _history_with(text: str) -> str:
    data = base64.b64encode(json.dumps({"note": text}).encode()).decode()
    return json.dumps({"events": [{"result": {"payloads": [{"data": data}]}}]})


def test_the_search_sees_inside_the_payloads() -> None:
    line, name = min(document_lines(DOCUMENT.read_bytes())), min(patient_names())
    assert leaks(_history_with(f"{line} {name.upper()}"), [line, name]) == {line, name}
    assert leaks(_history_with("AKIA" + "A" * 16), []) == {"a secret pattern"}
    assert leaks(_history_with("doc_1"), [line, name]) == set()


@pytest.mark.parametrize("path", sorted(HISTORIES.glob("*.json")), ids=lambda path: path.stem)
def test_a_saved_history_names_no_patient_and_holds_no_secret(path: Path) -> None:
    assert leaks(path.read_text("utf-8"), patient_names()) == set()


def _failure_of(work: Callable[[Any], object]) -> tuple[ApplicationError, str]:
    async def activity() -> None:
        await run_blocking(work)

    with pytest.raises(ApplicationError) as caught:
        asyncio.run(ActivityEnvironment().run(activity))
    failure = Failure()
    converter = DataConverter.default
    converter.failure_converter.to_failure(caught.value, converter.payload_converter, failure)
    return caught.value, str(failure)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ValueError(TEXT), "unexpected_error"),
        (UpstreamUnavailableError(TEXT), "upstream_unavailable"),
        (CareEvidenceError(TEXT, code="not_found"), "not_found"),
    ],
)
def test_a_failed_activity_leaves_only_a_code(
    error: Exception, code: str, capfd: pytest.CaptureFixture[str]
) -> None:
    configure_logging()

    def work(_stop: object) -> None:
        try:
            raise KeyError(TEXT)
        except KeyError as cause:
            raise error from cause

    raised, failure = _failure_of(work)
    assert (raised.type, raised.message) == (code, code)
    assert "Hemoglobin" not in failure and "Maria" not in failure
    output = capfd.readouterr()
    logged = json.loads(output.out)
    assert (logged["event"], logged["reason"]) == ("activity_failed", code)
    assert logged["error"] == type(error).__name__
    assert "Maria" not in output.out + output.err
