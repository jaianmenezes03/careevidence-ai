"""Emitted logs are redacted and correlated, independently of test order."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
import structlog

from careevidence.adapters.fhir import build_fixture_reader
from careevidence.domain.fhir import FhirReference
from careevidence.ingestion.corpus import load_corpus
from careevidence.telemetry.logging import (
    configure_logging,
    get_correlation_id,
    get_logger,
    set_correlation_id,
)
from tests.contract.fhir_contract import ALPHA_4, FIXTURE_DIR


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


def _emit(capsys: pytest.CaptureFixture[str], **fields: object) -> tuple[str, dict[str, Any]]:
    configure_logging(level="INFO", json_logs=True)
    get_logger("test").info("nested", **fields)
    output = capsys.readouterr().out
    return output, json.loads(output)


@pytest.mark.security
def test_nested_values_and_keys_are_redacted(capsys: pytest.CaptureFixture[str]) -> None:
    output, record = _emit(
        capsys,
        context={
            "contacts": [{"note": "write to reviewer@example.org"}, ("ssn 123-45-6789",)],
            "reviewer@example.org": 1,
            "deep": {"deeper": {"auth": "Bearer abcdefghijklmnop"}},
        },
        tags={"reviewer@example.org"},
        raw=b"ssn 123-45-6789",
        attempts=3,
        ratio=0.5,
        ok=True,
        nothing=None,
    )
    for secret in ("reviewer@example.org", "123-45-6789", "abcdefghijklmnop"):
        assert secret not in output
    assert record["context"]["contacts"][0]["note"] == "write to [REDACTED_EMAIL]"
    assert record["context"]["deep"]["deeper"]["auth"] == "Bearer [REDACTED_TOKEN]"
    assert (record["attempts"], record["ratio"], record["ok"], record["nothing"]) == (
        3,
        0.5,
        True,
        None,
    )


@pytest.mark.security
def test_sensitive_field_names_are_redacted_at_any_depth(
    capsys: pytest.CaptureFixture[str],
) -> None:
    output, record = _emit(
        capsys,
        password="opaque-value-1",
        request={
            "headers": {"Authorization": "opaque-value-2", "X-Api-Key": "opaque-value-3"},
            "patient": {"birthDate": "1955-11-28", "family": "Smitham825", "given": ["Cathy455"]},
            "address": {"line": ["1 Fictional Street"]},
        },
    )
    for secret in ("opaque-value", "1955-11-28", "Smitham825", "Cathy455", "Fictional Street"):
        assert secret not in output
    assert record["password"] == "[REDACTED]"
    assert record["request"]["address"] == "[REDACTED]"


@pytest.mark.security
def test_fhir_payloads_and_views_never_reach_logs(capsys: pytest.CaptureFixture[str]) -> None:
    corpus = load_corpus(FIXTURE_DIR / "fhir")
    bundle = next(b for b in corpus.bundles if b.patient_id == "patient_syn_04")
    patient = next(r for r in bundle.resources if r["resourceType"] == "Patient")
    reader = build_fixture_reader(FIXTURE_DIR / "fhir")
    view = reader.read_resource(ALPHA_4, FhirReference.parse("Patient/patient.syn.04"))

    output, record = _emit(
        capsys, response={"entry": [{"resource": patient}]}, view=view, views=[view]
    )

    for value in ("Smitham825", "Cathy455", patient["birthDate"], "patient_syn_04"):
        assert value not in output
    assert record["response"]["entry"][0]["resource"] == "[REDACTED_FHIR]"
    assert record["view"] == "[OBJECT ResourceView]"
    assert patient["birthDate"] not in repr(view)


@pytest.mark.security
def test_objects_errors_and_cycles_are_safe(capsys: pytest.CaptureFixture[str]) -> None:
    class Leaky:
        def __repr__(self) -> str:
            return "reviewer@example.org"

    cycle: dict[str, object] = {}
    cycle["self"] = cycle
    output, record = _emit(
        capsys,
        leaky=Leaky(),
        error=ValueError("failed for reviewer@example.org"),
        cycle=cycle,
        when=datetime(2026, 1, 1, tzinfo=UTC),
    )
    assert "reviewer@example.org" not in output
    assert record["leaky"] == "[OBJECT Leaky]"
    assert record["error"] == "ValueError: failed for [REDACTED_EMAIL]"
    assert "[TRUNCATED]" in output
    assert record["when"] == "2026-01-01T00:00:00+00:00"


@pytest.mark.security
def test_redaction_does_not_mutate_the_caller_data(capsys: pytest.CaptureFixture[str]) -> None:
    payload = {"password": "opaque-value", "items": ["reviewer@example.org"]}
    _emit(capsys, payload=payload)
    assert payload == {"password": "opaque-value", "items": ["reviewer@example.org"]}
