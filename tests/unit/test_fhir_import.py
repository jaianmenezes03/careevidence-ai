"""Ordering, idempotency and safety of the local-only FHIR importer."""

from __future__ import annotations

import copy
import json
import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import httpx
import pytest

from careevidence.domain.errors import (
    UpstreamDataError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.ingestion.corpus import Corpus, load_corpus
from careevidence.ingestion.fhir_import import import_corpus, import_order, open_local_importer
from tests.contract.fake_hapi import BASE_URL
from tests.contract.fhir_contract import FIXTURE_DIR

type Resource = dict[str, Any]


class WritableHapi:
    """Stores versions the way HAPI does: own version numbers, metadata and no-op updates."""

    def __init__(self) -> None:
        self.versions: dict[str, list[Resource]] = {}
        self.writes: list[str] = []
        self.fail_after: int | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/fhir/")
        if path == "metadata":
            return httpx.Response(
                200, json={"resourceType": "CapabilityStatement", "fhirVersion": "4.0.1"}
            )
        key = path.removesuffix("/_history")
        history = self.versions.setdefault(key, [])
        if request.method == "GET":
            if not history:
                return httpx.Response(404)
            entries = [{"resource": r} for r in reversed(history)]
            return httpx.Response(
                200, json={"resourceType": "Bundle", "type": "history", "entry": entries}
            )
        assert request.method == "PUT"
        if self.fail_after is not None and len(self.writes) >= self.fail_after:
            return httpx.Response(500, text=f"failed for {key}")
        if history and request.headers.get("if-match") != f'W/"{len(history)}"':
            return httpx.Response(409)
        body = json.loads(request.content)
        assert "versionId" not in body["meta"]
        body["meta"] |= {
            "versionId": str(len(history) + 1),
            "lastUpdated": "2030-01-01T00:00:00Z",
            "source": f"#{len(self.writes)}",
        }
        history.append(body)
        self.writes.append(f"{key}/_history/{len(history)}")
        return httpx.Response(200 if len(history) > 1 else 201, json=body)


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return load_corpus(FIXTURE_DIR / "fhir")


def _run(server: Callable[[httpx.Request], httpx.Response], corpus: Corpus) -> tuple[int, int]:
    with open_local_importer(BASE_URL, transport=httpx.MockTransport(server)) as client:
        report = import_corpus(client, corpus)
    return report.created, report.unchanged


def _references(value: Any) -> set[str]:
    if isinstance(value, dict):
        own = {value["reference"]} if isinstance(value.get("reference"), str) else set()
        return own.union(*(_references(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_references(v) for v in value))
    return set()


@pytest.mark.unit
def test_references_and_versions_are_written_in_order(corpus: Corpus) -> None:
    reversed_files = Corpus(
        tuple(replace(b, resources=b.resources[::-1]) for b in reversed(corpus.bundles))
    )
    assert import_order(reversed_files) == import_order(corpus)
    written: dict[str, int] = {}
    for resource in import_order(corpus):
        assert _references(resource) <= written.keys()
        key = f"{resource['resourceType']}/{resource['id']}"
        assert int(resource["meta"]["versionId"]) == written.get(key, 0) + 1
        written[key] = written.get(key, 0) + 1
    assert sum(written.values()) == sum(len(b.resources) for b in corpus.bundles)


@pytest.mark.unit
def test_repeated_import_creates_no_new_versions(corpus: Corpus) -> None:
    server = WritableHapi()
    assert _run(server, corpus) == (318, 0)
    assert "DocumentReference/doc.syn.007.01/_history/2" in server.writes
    assert _run(server, corpus) == (0, 318)
    assert len(server.writes) == 318


@pytest.mark.unit
def test_interrupted_import_resumes(corpus: Corpus) -> None:
    server = WritableHapi()
    server.fail_after = 317  # stops between two versions of the same document
    with pytest.raises(UpstreamUnavailableError) as caught:
        _run(server, corpus)
    assert "syn" not in caught.value.message
    server.fail_after = None
    assert _run(server, corpus) == (1, 317)


@pytest.mark.unit
@pytest.mark.parametrize(
    "change",
    [
        lambda history: history[0].update(status="entered-in-error"),
        lambda history: history.append(
            {**history[0], "meta": {**history[0]["meta"], "versionId": "2"}}
        ),
        lambda history: history[0]["meta"].update(versionId="3"),
    ],
)
def test_different_server_content_is_never_overwritten(
    corpus: Corpus, change: Callable[[list[Resource]], Any]
) -> None:
    server = WritableHapi()
    _run(server, corpus)
    change(server.versions["DocumentReference/doc.syn.008.01"])
    server.writes.clear()
    with pytest.raises(ValidationError, match="differs"):
        _run(server, corpus)
    assert server.writes == []


@pytest.mark.unit
def test_unexpected_version_after_a_write_is_an_error(corpus: Corpus) -> None:
    server = WritableHapi()

    def concurrent(request: httpx.Request) -> httpx.Response:
        response = server(request)
        if request.method != "PUT":
            return response
        body = copy.deepcopy(response.json())
        body["meta"]["versionId"] = "2"
        return httpx.Response(200, json=body)

    with pytest.raises(UpstreamDataError):
        _run(concurrent, corpus)
    assert len(server.writes) == 1


@pytest.mark.security
@pytest.mark.parametrize(
    "url",
    [
        "https://fhir.example/fhir",
        "http://10.0.0.5:8080/fhir",
        "http://127.0.0.1.example/fhir",
        "http://127.0.0.1@fhir.example/fhir",
    ],
)
def test_non_local_target_is_refused_before_any_request(url: str) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200)

    transport = httpx.MockTransport(handler)
    with pytest.raises(ValueError, match="FHIR"), open_local_importer(url, transport=transport):
        pass
    assert calls == []


@pytest.mark.unit
def test_readiness_waits_for_the_server_and_checks_the_fhir_version() -> None:
    answers = iter([503, 200])

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(next(answers), json={"fhirVersion": "4.0.1"})

    with open_local_importer(BASE_URL, transport=httpx.MockTransport(handler)) as client:
        client.wait_until_ready(seconds=5, interval=0)

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with (
        open_local_importer(BASE_URL, transport=httpx.MockTransport(refused)) as client,
        pytest.raises(UpstreamUnavailableError),
    ):
        client.wait_until_ready(seconds=0.05, interval=0.01)

    def wrong_version(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"fhirVersion": "5.0.0"})

    with (
        open_local_importer(BASE_URL, transport=httpx.MockTransport(wrong_version)) as client,
        pytest.raises(UpstreamDataError),
    ):
        client.wait_until_ready(seconds=5, interval=0)


@pytest.mark.security
def test_importer_keeps_the_http_library_silent(
    corpus: Corpus, caplog: pytest.LogCaptureFixture
) -> None:
    logger = logging.getLogger("httpx")
    previous = logger.level
    logger.setLevel(logging.NOTSET)
    caplog.set_level(logging.DEBUG)
    try:
        _run(WritableHapi(), corpus)
        assert caplog.records == []
    finally:
        logger.setLevel(previous)
