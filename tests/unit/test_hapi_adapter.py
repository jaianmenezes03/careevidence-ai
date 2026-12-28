"""Failure handling, limits and log safety of the GET-only HAPI source."""

from __future__ import annotations

import copy
import json
import logging
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from careevidence.adapters.config import Settings
from careevidence.adapters.fhir import HapiLimits, ScopedFhirReader, open_hapi_reader
from careevidence.api.app import create_app
from careevidence.domain.errors import (
    CareEvidenceError,
    NotFoundError,
    UpstreamDataError,
    UpstreamUnavailableError,
)
from careevidence.domain.fhir import DocumentFilters, FhirReference
from careevidence.ingestion.corpus import load_corpus
from careevidence.telemetry.logging import configure_logging
from tests.contract.fake_hapi import BASE_URL
from tests.contract.fhir_contract import ALPHA_4, AMENDED_ORDER, FIXTURE_DIR, LATER

type Handler = Callable[[httpx.Request], httpx.Response]
type Resource = dict[str, Any]

PATIENT = FhirReference.parse("Patient/patient.syn.04")
LIMITS = HapiLimits(backoff_seconds=0)


def _record(resource_id: str, version: str = "1") -> Resource:
    return copy.deepcopy(
        next(
            r
            for b in load_corpus(FIXTURE_DIR / "fhir").bundles
            for r in b.resources
            if r["id"] == resource_id and r["meta"]["versionId"] == version
        )
    )


def _open(
    handler: Handler, limits: HapiLimits = LIMITS
) -> AbstractContextManager[ScopedFhirReader]:
    return open_hapi_reader(BASE_URL, limits=limits, transport=httpx.MockTransport(handler))


def _bundle(*resources: Resource, next_url: str | None = None, kind: str = "searchset") -> Resource:
    links = [] if next_url is None else [{"relation": "next", "url": next_url}]
    entries = [{"resource": r} for r in resources]
    return {"resourceType": "Bundle", "type": kind, "link": links, "entry": entries}


def _list(reader: ScopedFhirReader) -> list[str]:
    documents = reader.list_documents(ALPHA_4, ALPHA_4.patient_id, DocumentFilters(as_of=LATER))
    return [d.pointer.reference.resource_id for d in documents]


@pytest.mark.unit
@pytest.mark.parametrize("status", [404, 410])
def test_absent_or_deleted_record_is_not_found(status: int) -> None:
    with _open(lambda _: httpx.Response(status)) as reader, pytest.raises(NotFoundError):
        reader.read_resource(ALPHA_4, PATIENT)


@pytest.mark.unit
def test_missing_search_endpoint_is_not_an_empty_result() -> None:
    with _open(lambda _: httpx.Response(404)) as reader, pytest.raises(UpstreamUnavailableError):
        _list(reader)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("status", "attempts"), [(503, 3), (502, 3), (504, 3), (429, 3), (500, 1), (400, 1), (401, 1)]
)
def test_only_temporary_failures_are_retried(status: int, attempts: int) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, text="failed for Patient/patient.syn.04")

    with _open(handler) as reader, pytest.raises(UpstreamUnavailableError) as caught:
        reader.read_resource(ALPHA_4, PATIENT)
    assert len(calls) == attempts
    assert "syn" not in caught.value.message


@pytest.mark.unit
def test_timeouts_are_retried_then_reported() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ReadTimeout("slow", request=request)

    with _open(handler) as reader, pytest.raises(UpstreamUnavailableError):
        reader.read_resource(ALPHA_4, PATIENT)
    assert len(calls) == 3


@pytest.mark.unit
def test_read_recovers_after_one_temporary_failure() -> None:
    answers = iter([httpx.Response(503), httpx.Response(200, json=_record("patient.syn.04"))])
    with _open(lambda _: next(answers)) as reader:
        assert reader.read_resource(ALPHA_4, PATIENT).pointer.reference.version == "1"


@pytest.mark.unit
def test_total_time_is_bounded_across_requests() -> None:
    with (
        _open(lambda _: httpx.Response(200, json=_bundle()), HapiLimits(total_seconds=0)) as reader,
        pytest.raises(UpstreamUnavailableError),
    ):
        _list(reader)


@pytest.mark.unit
@pytest.mark.parametrize(
    "response",
    [
        lambda: httpx.Response(200, content=b"<html>patient.syn.04</html>"),
        lambda: httpx.Response(200, content=b"\xff\xfe"),
        lambda: httpx.Response(200, content=b"[" * 200_000),
        lambda: httpx.Response(200, json=[]),
        lambda: httpx.Response(200, json={}),
        lambda: httpx.Response(200, json={"resourceType": "OperationOutcome"}),
        lambda: httpx.Response(200, json=_record("patient.syn.05")),
        lambda: httpx.Response(200, headers={"content-encoding": "gzip"}, stream=_Chunks(1)),
    ],
)
def test_malformed_payload_is_an_upstream_error(response: Callable[[], httpx.Response]) -> None:
    with _open(lambda _: response()) as reader:
        with pytest.raises(UpstreamDataError) as read_error:
            reader.read_resource(ALPHA_4, PATIENT)
        with pytest.raises(UpstreamDataError):
            _list(reader)
    assert "syn" not in read_error.value.message


@pytest.mark.unit
@pytest.mark.parametrize(
    "corrupt",
    [
        lambda b: b.update(type="collection"),
        lambda b: b.update(entry={}),
        lambda b: b.update(link="next"),
        lambda b: b.update(link=[{"relation": "next"}]),
        lambda b: b["entry"].append({}),
        lambda b: b["entry"].append("x"),
        lambda b: b["entry"].append({"resource": {"resourceType": "OperationOutcome"}}),
        lambda b: b["entry"][0]["resource"].pop("meta"),
        lambda b: b["entry"][0]["resource"].update(id="../x", meta={"versionId": "2"}),
    ],
)
def test_malformed_bundle_is_an_upstream_error(corrupt: Callable[[Resource], Any]) -> None:
    bundle = _bundle(_record("doc.syn.008.01"))
    corrupt(bundle)
    with (
        _open(lambda _: httpx.Response(200, json=bundle)) as reader,
        pytest.raises(UpstreamDataError),
    ):
        _list(reader)


class _Chunks(httpx.SyncByteStream):
    def __init__(self, count: int) -> None:
        self.served = 0
        self._count = count

    def __iter__(self) -> Iterator[bytes]:
        for _ in range(self._count):
            self.served += 1
            yield b" " * 100


@pytest.mark.unit
def test_oversized_response_is_abandoned_early() -> None:
    body = _Chunks(1000)
    limits = HapiLimits(max_response_bytes=1000)
    with (
        _open(lambda _: httpx.Response(200, stream=body), limits) as reader,
        pytest.raises(UpstreamDataError),
    ):
        reader.read_resource(ALPHA_4, PATIENT)
    assert body.served < 20


@pytest.mark.security
@pytest.mark.parametrize(
    "next_url",
    [
        "https://attacker.example/fhir?_getpages=1",
        "http://127.0.0.1:9999/fhir?_getpages=1",
        "https://127.0.0.1:8080/fhir?_getpages=1",
        "http://127.0.0.1:8080@attacker.example/fhir?_getpages=1",
        "http://user:pass@127.0.0.1:8080/fhir?_getpages=1",
        "http://127.0.0.1:8080/admin",
        "http://127.0.0.1:8080/fhir/../admin",
        "http://127.0.0.1:8080/fhir/Patient",
        "//attacker.example/fhir",
        "?_getpages=1",
        "http://[bad",
    ],
)
def test_paging_link_outside_the_server_is_never_followed(next_url: str) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_bundle(next_url=next_url))

    with _open(handler) as reader, pytest.raises(UpstreamDataError):
        _list(reader)
    assert len(calls) == 1


@pytest.mark.security
def test_redirect_is_never_followed() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(302, headers={"location": "https://attacker.example/"})

    with _open(handler) as reader, pytest.raises(UpstreamUnavailableError):
        reader.read_resource(ALPHA_4, PATIENT)
    assert len(calls) == 1


@pytest.mark.unit
def test_endless_paging_fails_instead_of_truncating() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_bundle(next_url=f"{BASE_URL}?_getpages=1"))

    with _open(handler, HapiLimits(max_pages=4)) as reader, pytest.raises(UpstreamDataError):
        _list(reader)
    assert len(calls) == 4


@pytest.mark.security
def test_response_owned_by_another_patient_is_refused() -> None:
    foreign = _record("doc.syn.009.01")

    def handler(request: httpx.Request) -> httpx.Response:
        is_search = "patient" in request.url.params
        return httpx.Response(200, json=_bundle(foreign) if is_search else foreign)

    with _open(handler) as reader:
        with pytest.raises(NotFoundError):
            reader.read_resource(ALPHA_4, FhirReference.parse("DocumentReference/doc.syn.009.01"))
        with pytest.raises(UpstreamDataError):
            _list(reader)


@pytest.mark.unit
def test_history_skips_deletions_and_rejects_other_records() -> None:
    current = _record(AMENDED_ORDER.resource_id, "2")
    history = _bundle(current, kind="history")
    history["entry"].insert(0, {"request": {"method": "DELETE", "url": str(AMENDED_ORDER)}})

    def handler(request: httpx.Request) -> httpx.Response:
        is_history = request.url.path.endswith("/_history")
        return httpx.Response(200, json=history if is_history else _bundle(current))

    with _open(handler) as reader:
        assert _list(reader) == [AMENDED_ORDER.resource_id]
        history["entry"].append({"resource": _record("doc.syn.008.01")})
        with pytest.raises(UpstreamDataError):
            _list(reader)


@pytest.mark.security
@pytest.mark.parametrize(
    "base_url",
    [
        "http://fhir.example/fhir",
        "ftp://127.0.0.1/fhir",
        "http://user:secret@127.0.0.1:8080/fhir",
        "http://127.0.0.1:8080/fhir?x=secret",
        "http://127.0.0.1:8080/fhir#secret",
        "/fhir",
        "http://[secret",
    ],
)
def test_unsafe_base_url_rejected_without_echoing_it(base_url: str) -> None:
    with pytest.raises(ValueError, match="FHIR base URL") as caught, open_hapi_reader(base_url):
        pass
    assert "secret" not in str(caught.value)


@pytest.mark.unit
def test_default_setting_and_https_gateway_are_accepted() -> None:
    for url in (Settings(_env_file=None).fhir_base_url, "https://gateway.example/fhir/"):
        with open_hapi_reader(url):
            pass


class _QuietHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = json.dumps(_record("patient.syn.04")).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Keep the test server quiet."""


@pytest.fixture
def http_loggers() -> Iterator[None]:
    """Start from the library defaults, whatever ran before, and put the levels back."""
    loggers = [logging.getLogger(name) for name in ("httpx", "httpcore")]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.NOTSET)
    yield
    for logger, level in zip(loggers, levels, strict=True):
        logger.setLevel(level)


@pytest.mark.security
@pytest.mark.usefixtures("http_loggers")
def test_http_library_never_logs_patient_ids(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    server = HTTPServer(("127.0.0.1", 0), _QuietHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/fhir"
    try:
        # Control: without the adapter, the library does expose the ID at this level.
        httpx.get(f"{url}/{PATIENT}", trust_env=False)
        assert "patient.syn.04" in caplog.text
        caplog.clear()

        with open_hapi_reader(url) as reader:
            reader.read_resource(ALPHA_4, PATIENT)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert caplog.records == []


@pytest.mark.security
@pytest.mark.usefixtures("http_loggers")
def test_logging_setup_also_silences_the_http_library(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    configure_logging(level="DEBUG")
    transport = httpx.MockTransport(lambda _: httpx.Response(200))
    with httpx.Client(transport=transport) as client:
        client.get(f"{BASE_URL}/{PATIENT}")
    assert "patient.syn.04" not in caplog.text


@pytest.mark.contract
@pytest.mark.parametrize("error", [UpstreamDataError(), UpstreamUnavailableError()])
def test_upstream_errors_become_a_sanitized_502(error: CareEvidenceError) -> None:
    app = create_app(Settings(_env_file=None))

    @app.get("/boom")
    def boom() -> None:
        raise error from RuntimeError("Patient/patient.syn.04")

    response = TestClient(app).get("/boom")
    assert response.status_code == 502
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"].endswith(error.code)
    assert "syn" not in response.text
