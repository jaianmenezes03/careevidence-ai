"""Privileged import of the synthetic corpus into a FHIR server on this machine only.

This is the only code that writes to a FHIR server. The application adapter stays GET-only.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import httpx

from careevidence.adapters.fhir.hapi import is_loopback, parse_base_url
from careevidence.adapters.fhir.projection import Resource, content_sha256
from careevidence.domain.errors import (
    UpstreamDataError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.ingestion.corpus import Corpus
from careevidence.telemetry.logging import silence_http_client_logs

_FHIR_VERSION = "4.0.1"
_CONTENT_TYPE = "application/fhir+json"
_TIMEOUT_SECONDS = 30.0
# HAPI refuses references to records it does not have yet, so referenced types come first.
_TYPE_ORDER = (
    "Organization",
    "Practitioner",
    "Questionnaire",
    "Patient",
    "Coverage",
    "Encounter",
    "Condition",
    "Observation",
    "DiagnosticReport",
    "ServiceRequest",
    "QuestionnaireResponse",
    "DocumentReference",
)


@dataclass(frozen=True, slots=True)
class ImportReport:
    created: int
    unchanged: int


def _key(resource: Resource) -> str:
    return f"{resource['resourceType']}/{resource['id']}"


def import_order(corpus: Corpus) -> list[Resource]:
    """Order versions so that references and earlier versions always come first."""
    return sorted(
        (r for b in corpus.bundles for r in b.resources),
        key=lambda r: (
            int(r["meta"]["versionId"]),
            _TYPE_ORDER.index(r["resourceType"]),
            r["id"],
        ),
    )


class LocalFhirImporter:
    """Write client. Build it with :func:`open_local_importer`, which checks the target."""

    def __init__(self, client: httpx.Client, base_url: httpx.URL) -> None:
        self._client = client
        self._base = base_url

    def wait_until_ready(self, *, seconds: float, interval: float = 2.0) -> None:
        """Poll the server from the host: the HAPI image has no shell for a health check."""
        deadline = time.monotonic() + seconds
        while True:
            try:
                response = self._client.get(f"{self._base}/metadata")
            except httpx.TransportError:
                response = None
            if response is not None and response.status_code == 200:
                if _json(response).get("fhirVersion") != _FHIR_VERSION:
                    raise UpstreamDataError("The FHIR server does not run FHIR R4 4.0.1.")
                return
            if time.monotonic() >= deadline:
                raise UpstreamUnavailableError
            time.sleep(interval)

    def stored_versions(self, key: str) -> list[Resource]:
        """Return the versions on the server, oldest first."""
        response = self._send("GET", f"{key}/_history")
        if response.status_code == 404:
            return []
        if response.status_code != 200:
            raise UpstreamUnavailableError
        bundle = _json(response)
        links = bundle.get("link", [])
        if any(link.get("relation") == "next" for link in links):
            raise ValidationError(f"Server history of {key} differs from the corpus.")
        # A deletion entry has no resource; the empty record never matches the corpus.
        return [entry.get("resource", {}) for entry in reversed(bundle.get("entry", []))]

    def write(self, resource: Resource) -> None:
        """Store one version and confirm that the server gave it the expected number."""
        version = int(resource["meta"]["versionId"])
        meta = {k: v for k, v in resource["meta"].items() if k != "versionId"}
        headers = {"If-Match": f'W/"{version - 1}"'} if version > 1 else {}
        response = self._send("PUT", _key(resource), {**resource, "meta": meta}, headers)
        if response.status_code not in {200, 201}:
            raise UpstreamUnavailableError
        if not _same_version(_json(response), resource):
            raise UpstreamDataError

    def _send(
        self,
        method: str,
        path: str,
        body: Resource | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            return self._client.request(method, f"{self._base}/{path}", json=body, headers=headers)
        except httpx.TransportError:
            raise UpstreamUnavailableError from None


def _json(response: httpx.Response) -> Resource:
    try:
        payload = response.json()
    except ValueError:
        raise UpstreamDataError from None
    if not isinstance(payload, dict):
        raise UpstreamDataError
    return payload


def _same_version(stored: Resource, expected: Resource) -> bool:
    return stored.get("meta", {}).get("versionId") == expected["meta"][
        "versionId"
    ] and content_sha256(stored) == content_sha256(expected)


def import_corpus(client: LocalFhirImporter, corpus: Corpus) -> ImportReport:
    """Write the missing versions. Anything unexpected on the server stops it before writing."""
    ordered = import_order(corpus)
    expected: dict[str, list[Resource]] = {}
    for resource in ordered:
        expected.setdefault(_key(resource), []).append(resource)

    present: set[tuple[str, str]] = set()
    for key, versions in expected.items():
        stored = client.stored_versions(key)
        if len(stored) > len(versions) or not all(
            _same_version(s, e) for s, e in zip(stored, versions, strict=False)
        ):
            raise ValidationError(f"Server history of {key} differs from the corpus.")
        present.update((key, e["meta"]["versionId"]) for e in versions[: len(stored)])

    missing = [r for r in ordered if (_key(r), r["meta"]["versionId"]) not in present]
    for resource in missing:
        client.write(resource)
    return ImportReport(created=len(missing), unchanged=len(present))


@contextmanager
def open_local_importer(
    base_url: str, *, transport: httpx.BaseTransport | None = None
) -> Iterator[LocalFhirImporter]:
    """Open a write client, refusing any server that is not on this machine."""
    url = parse_base_url(base_url)
    if not is_loopback(url.host):
        raise ValueError("The FHIR import only writes to a server on this machine.")
    silence_http_client_logs()
    with httpx.Client(
        headers={
            "Accept": _CONTENT_TYPE,
            "Content-Type": _CONTENT_TYPE,
            "Prefer": "return=representation",
        },
        timeout=_TIMEOUT_SECONDS,
        follow_redirects=False,
        trust_env=False,
        transport=transport,
    ) as client:
        yield LocalFhirImporter(client, url)
