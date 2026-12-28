"""GET-only HAPI FHIR source. Its records stay untrusted until the scoped reader checks them."""

from __future__ import annotations

import json
import time
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from ipaddress import ip_address
from typing import Any

import httpx

from careevidence.adapters.fhir.projection import TENANT_SHARED_TYPES, Resource
from careevidence.adapters.fhir.reader import ScopedFhirReader
from careevidence.domain.errors import UpstreamDataError, UpstreamUnavailableError, ValidationError
from careevidence.domain.fhir import FhirReference, ResourceType
from careevidence.telemetry.logging import silence_http_client_logs

_ABSENT = frozenset({404, 410})
_TEMPORARY = frozenset({429, 502, 503, 504})
_FIRST_VERSION = "1"
_HEADERS = {
    "Accept": "application/fhir+json",
    # Compressed bodies are refused, so the size limit always counts real bytes.
    "Accept-Encoding": "identity",
    # HAPI may otherwise answer a search from a result cached before the latest import.
    "Cache-Control": "no-cache",
    # Ask for an error instead of a search that silently ignores the patient filter.
    "Prefer": "handling=strict",
}


@dataclass(frozen=True, slots=True)
class HapiLimits:
    """Bounds for one read operation, including its pages, history and retries."""

    request_seconds: float = 5.0
    total_seconds: float = 30.0
    attempts: int = 3
    backoff_seconds: float = 0.2
    page_size: int = 100
    max_pages: int = 20
    max_response_bytes: int = 5_000_000


def _is_loopback(host: str) -> bool:
    try:
        return host == "localhost" or ip_address(host).is_loopback
    except ValueError:
        return False


def _parse_base_url(value: str) -> httpx.URL:
    """Accept HTTPS, or plain HTTP on this machine. Errors never echo the value."""
    try:
        url = httpx.URL(value.rstrip("/"))
    except httpx.InvalidURL:
        raise ValueError("Invalid FHIR base URL.") from None
    if not url.host or url.userinfo or url.query or url.fragment:
        raise ValueError("The FHIR base URL must be absolute, without credentials or query.")
    if url.scheme != "https" and not (url.scheme == "http" and _is_loopback(url.host)):
        raise ValueError("The FHIR base URL must use HTTPS outside this machine.")
    return url


class HapiFhirSource:
    """Reads single versions and patient-owned records with a fixed set of queries."""

    def __init__(self, client: httpx.Client, base_url: httpx.URL, limits: HapiLimits) -> None:
        self._client = client
        self._base = base_url
        self._limits = limits

    def read(self, reference: FhirReference) -> Resource | None:
        payload = self._get(self._url(str(reference)), {}, self._deadline(), allow_absent=True)
        if payload is None:
            return None
        _require_record(payload, reference.resource_type, reference.resource_id)
        return payload

    def patient_versions(
        self, patient_id: str, types: Iterable[ResourceType]
    ) -> Iterable[Resource]:
        deadline = self._deadline()
        return [
            version
            for resource_type in types
            if resource_type not in TENANT_SHARED_TYPES
            for current in self._search(resource_type, patient_id, deadline)
            for version in self._all_versions(resource_type, current, deadline)
        ]

    def _deadline(self) -> float:
        return time.monotonic() + self._limits.total_seconds

    def _url(self, path: str) -> httpx.URL:
        return httpx.URL(f"{self._base}/{path}")

    def _search(
        self, resource_type: ResourceType, patient_id: str, deadline: float
    ) -> Iterator[Resource]:
        query = (
            {"_id": patient_id}
            if resource_type is ResourceType.PATIENT
            else {"patient": f"{ResourceType.PATIENT}/{patient_id}"}
        )
        for entry in self._entries(self._url(resource_type), query, "searchset", deadline):
            yield _require_record(entry.get("resource"), resource_type)

    def _all_versions(
        self, resource_type: ResourceType, current: Resource, deadline: float
    ) -> list[Resource]:
        """Return every version, oldest first. A first version needs no history request."""
        meta = current.get("meta")
        if not isinstance(meta, dict) or "versionId" not in meta:
            raise UpstreamDataError
        if meta["versionId"] == _FIRST_VERSION:
            return [current]
        try:
            reference = FhirReference(resource_type, current["id"])
        except ValidationError:  # the server's mistake, not the caller's
            raise UpstreamDataError from None
        url = self._url(f"{reference}/_history")
        versions = [
            _require_record(entry.get("resource"), resource_type, reference.resource_id)
            for entry in self._entries(url, {}, "history", deadline)
            if not _is_deletion(entry)
        ]
        return versions[::-1]

    def _entries(
        self, url: httpx.URL, query: Mapping[str, str], bundle_type: str, deadline: float
    ) -> Iterator[dict[str, Any]]:
        """Walk every page, or fail. A partial result is never returned as complete."""
        first = url
        params = {**query, "_count": str(self._limits.page_size)}
        for _ in range(self._limits.max_pages):
            bundle = self._get(url, params, deadline)
            if (
                bundle is None
                or bundle.get("resourceType") != "Bundle"
                or bundle.get("type") != bundle_type
            ):
                raise UpstreamDataError
            yield from _dicts(bundle, "entry")
            links = [k.get("url") for k in _dicts(bundle, "link") if k.get("relation") == "next"]
            if not links:
                return
            url, params = self._next_page(links[0], first), {}
        raise UpstreamDataError

    def _next_page(self, value: object, first: httpx.URL) -> httpx.URL:
        """Follow a paging link only to the FHIR root or the endpoint already being read."""
        if not isinstance(value, str):
            raise UpstreamDataError
        try:
            url = httpx.URL(value)
        except httpx.InvalidURL:
            raise UpstreamDataError from None
        same_origin = (url.scheme, url.host, url.port) == (
            self._base.scheme,
            self._base.host,
            self._base.port,
        )
        if not same_origin or url.userinfo or url.path not in {self._base.path, first.path}:
            raise UpstreamDataError
        return url

    def _get(
        self,
        url: httpx.URL,
        params: Mapping[str, str],
        deadline: float,
        *,
        allow_absent: bool = False,
    ) -> Resource | None:
        target = url.copy_merge_params(params) if params else url
        for attempt in range(self._limits.attempts):
            if attempt:
                time.sleep(self._limits.backoff_seconds * 2 ** (attempt - 1))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            timeout = min(self._limits.request_seconds, remaining)
            try:
                with self._client.stream("GET", target, timeout=timeout) as response:
                    if response.status_code == 200:
                        return _parse(self._read_body(response, deadline))
                    if allow_absent and response.status_code in _ABSENT:
                        return None
                    if response.status_code not in _TEMPORARY:
                        break
            except httpx.TransportError:
                continue
        # Raised outside the handler: the library error carries the URL and its patient ID.
        raise UpstreamUnavailableError

    def _read_body(self, response: httpx.Response, deadline: float) -> bytes:
        if response.headers.get("content-encoding", "identity") != "identity":
            raise UpstreamDataError
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > self._limits.max_response_bytes:
                raise UpstreamDataError
            if time.monotonic() > deadline:
                raise UpstreamUnavailableError
        return bytes(body)


def _parse(body: bytes) -> Resource:
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        raise UpstreamDataError from None
    if not isinstance(payload, dict):
        raise UpstreamDataError
    return payload


def _dicts(bundle: Resource, key: str) -> list[dict[str, Any]]:
    items = bundle.get(key, [])
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise UpstreamDataError
    return items


def _require_record(
    value: object, resource_type: ResourceType, resource_id: str | None = None
) -> Resource:
    """Return the value if it is the kind of record that was asked for."""
    if (
        not isinstance(value, dict)
        or value.get("resourceType") != resource_type
        or not isinstance(value.get("id"), str)
        or resource_id not in {None, value["id"]}
    ):
        raise UpstreamDataError
    return value


def _is_deletion(entry: Mapping[str, Any]) -> bool:
    request = entry.get("request")
    return (
        "resource" not in entry and isinstance(request, dict) and request.get("method") == "DELETE"
    )


@contextmanager
def open_hapi_reader(
    base_url: str,
    *,
    limits: HapiLimits | None = None,
    transport: httpx.BaseTransport | None = None,
) -> Iterator[ScopedFhirReader]:
    """Open a scoped reader over a HAPI server and close its connections at the end."""
    url = _parse_base_url(base_url)
    silence_http_client_logs()
    # Proxy variables and .netrc must not reroute patient queries, so the environment is ignored.
    with httpx.Client(
        headers=_HEADERS, follow_redirects=False, trust_env=False, transport=transport
    ) as client:
        yield ScopedFhirReader(HapiFhirSource(client, url, limits or HapiLimits()))
