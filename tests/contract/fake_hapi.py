"""In-memory stand-in for the HAPI endpoints the adapter uses. It is not proof of real HAPI."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import httpx

from careevidence.ingestion.corpus import Corpus

type Resource = dict[str, Any]

BASE_URL = "http://127.0.0.1:8080/fhir"
_OWNER_FIELDS = ("subject", "beneficiary")


class FakeHapi:
    """Serves current reads, version reads, patient searches and paged history."""

    def __init__(self, corpus: Corpus, *, page_size: int = 2) -> None:
        self.requests: list[httpx.Request] = []
        self._page_size = page_size
        self._pages: dict[str, tuple[str, list[Resource]]] = {}
        self._versions: dict[str, list[Resource]] = defaultdict(list)
        for resource in (r for b in corpus.bundles for r in b.resources):
            self._versions[f"{resource['resourceType']}/{resource['id']}"].append(resource)
        for versions in self._versions.values():
            versions.sort(key=lambda r: int(r["meta"]["versionId"]))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        parts = request.url.path.removeprefix("/fhir").strip("/").split("/")
        params = request.url.params
        match parts:
            case [""]:
                kind, rest = self._pages[params["_getpages"]]
                return self._page(kind, rest)
            case [resource_type]:
                return self._page("searchset", self._search(resource_type, params))
            case [resource_type, resource_id]:
                return self._one(self._versions.get(f"{resource_type}/{resource_id}", [])[-1:])
            case [resource_type, resource_id, "_history"]:
                versions = self._versions.get(f"{resource_type}/{resource_id}", [])
                return self._page("history", versions[::-1])
            case [resource_type, resource_id, "_history", version]:
                versions = self._versions.get(f"{resource_type}/{resource_id}", [])
                return self._one([r for r in versions if r["meta"]["versionId"] == version])
        return httpx.Response(400)

    @staticmethod
    def _one(found: list[Resource]) -> httpx.Response:
        if not found:
            return httpx.Response(404, json={"resourceType": "OperationOutcome"})
        return httpx.Response(200, json=found[0])

    def _search(self, resource_type: str, params: httpx.QueryParams) -> list[Resource]:
        current = [v[-1] for k, v in self._versions.items() if k.startswith(f"{resource_type}/")]
        if "_id" in params:
            return [r for r in current if r["id"] == params["_id"]]
        return [
            r
            for r in current
            if any(r.get(f, {}).get("reference") == params["patient"] for f in _OWNER_FIELDS)
        ]

    def _page(self, kind: str, resources: list[Resource]) -> httpx.Response:
        links = []
        if len(resources) > self._page_size:
            token = f"page-{len(self._pages)}"
            self._pages[token] = (kind, resources[self._page_size :])
            links.append({"relation": "next", "url": f"{BASE_URL}?_getpages={token}"})
        entries = [{"resource": r} for r in resources[: self._page_size]]
        bundle = {"resourceType": "Bundle", "type": kind, "link": links, "entry": entries}
        return httpx.Response(200, json=bundle)
