"""The indexes of one alias in OpenSearch: create, read back, switch, withdraw and drop."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict

from careevidence.adapters.search.opensearch import (
    OpenSearchClient,
    OpenSearchIndex,
    OpenSearchRetriever,
)
from careevidence.adapters.search.opensearch_documents import (
    VECTOR,
    IndexKind,
    Json,
    from_document,
    versions_filter,
    withdraw_script,
)
from careevidence.domain.errors import UpstreamDataError, UpstreamUnavailableError
from careevidence.domain.validation import require
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.embeddings import EmbeddedChunk, VectorSpace
from careevidence.retrieval.index_lifecycle import IndexManifest, Published, Withdrawal
from careevidence.retrieval.ports import EncoderPort
from careevidence.retrieval.scope import PatientSearchScope, PolicySearchScope

_PREVIOUS = "-previous"
_ALIAS = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_BUILD_ID = re.compile(r"[a-z0-9]{1,40}")


class OpenSearchIndexStore[S: (PatientSearchScope, PolicySearchScope)]:
    """Implements ``IndexStore``. Indexes are named ``<alias>--<build ID>``.

    The double dash cannot appear in an alias, so no alias can reach the indexes of another.
    """

    def __init__(
        self, client: OpenSearchClient, alias: str, kind: IndexKind, encoder: EncoderPort
    ) -> None:
        require(
            _ALIAS.fullmatch(alias) is not None
            and len(alias) <= 40
            and not alias.endswith(_PREVIOUS),
            "Invalid index alias.",
        )
        self.client = client
        self.alias = alias
        self._kind = kind
        self._encoder = encoder

    def published(self) -> Published:
        aliases = self._aliases()
        return Published(
            live=_holder(aliases, self.alias),
            previous=_holder(aliases, self.alias + _PREVIOUS),
        )

    def names(self) -> frozenset[str]:
        return frozenset(self._aliases())

    def create(self, build_id: str, manifest: IndexManifest) -> str:
        name = f"{self.alias}--{build_id}"
        self._index(name).create(asdict(manifest))
        return name

    def add(self, name: str, chunks: Sequence[EmbeddedChunk]) -> None:
        self._index(name).add(chunks)

    def refresh(self, name: str) -> None:
        self._index(name).refresh()

    def contents(self, name: str) -> Iterator[IndexedChunk]:
        """Read page by page in ID order. Nothing else writes to the index meanwhile."""
        size = self.client.limits.max_hits
        body: Json = {
            "query": {"match_all": {}},
            "size": size,
            "sort": [{"chunk_id": "asc"}],
            "_source": {"excludes": [VECTOR]},
        }
        while True:
            hits = self.client.search(self._own(name), body)
            for hit in hits:
                yield from_document(hit.get("_source"), self._kind)
            if len(hits) < size:
                return
            try:
                body["search_after"] = hits[-1]["sort"]
            except KeyError:
                raise UpstreamDataError from None

    def reader(self, name: str) -> OpenSearchRetriever[S]:
        return OpenSearchRetriever.open(self.client, self._own(name), self._kind, self._encoder)

    def switch(self, before: Published, after: Published) -> None:
        """One request, applied as a whole. It fails if an alias is not where it should be."""
        previous = self.alias + _PREVIOUS
        moves = (
            (self.alias, before.live, after.live),
            (previous, before.previous, after.previous),
        )
        actions: list[Json] = [
            {"remove": {"index": self._own(old), "alias": alias, "must_exist": True}}
            for alias, old, _ in moves
            if old is not None
        ]
        actions += [
            {"add": {"index": self._own(new), "alias": alias}}
            for alias, _, new in moves
            if new is not None
        ]
        answer = self.client.call("POST", "/_aliases", body={"actions": actions})
        if answer.get("acknowledged") is not True:
            raise UpstreamUnavailableError

    def withdraw(self, name: str, withdrawal: Withdrawal) -> int:
        require(self._kind is IndexKind.PATIENT, "Only patient documents can be withdrawn.")
        path = f"/{self._own(name)}"
        later = {"query": versions_filter(withdrawal, recorded_later=True)}
        count = self.client.call("POST", f"{path}/_count", body=later).get("count")
        if count != 0:
            raise UpstreamDataError("A version was recorded after the withdrawal.")
        body: Json = {
            "query": versions_filter(withdrawal, recorded_later=False),
            "script": withdraw_script(withdrawal),
        }
        answer = self.client.call(
            "POST",
            f"{path}/_update_by_query?refresh=true",
            body=body,
            seconds=self.client.limits.bulk_seconds,
        )
        updated = answer.get("updated")
        if (
            not isinstance(updated, int)
            or updated != answer.get("total")
            or answer.get("failures") != []
            or answer.get("timed_out") is not False
        ):
            raise UpstreamDataError("The withdrawal did not reach every chunk.")
        return updated

    def drop(self, name: str) -> None:
        self.client.call("DELETE", f"/{self._own(name)}")

    def _index(self, name: str) -> OpenSearchIndex:
        space = VectorSpace.of(self._encoder)
        return OpenSearchIndex(self.client, self._own(name), self._kind, space)

    def _own(self, name: str) -> str:
        prefix = f"{self.alias}--"
        require(
            name.startswith(prefix) and _BUILD_ID.fullmatch(name.removeprefix(prefix)) is not None,
            "The index name does not belong to this alias.",
        )
        return name

    def _aliases(self) -> dict[str, frozenset[str]]:
        """An empty answer means no index. A missing engine is an error."""
        answer = self.client.call("GET", f"/{self.alias}--*/_alias")
        try:
            return {self._own(name): frozenset(v["aliases"]) for name, v in answer.items()}
        except (KeyError, TypeError):
            raise UpstreamDataError from None


def _holder(indexes: Mapping[str, frozenset[str]], alias: str) -> str | None:
    found = [name for name, aliases in indexes.items() if alias in aliases]
    if len(found) > 1:
        raise UpstreamDataError("The alias points to more than one index.")
    return found[0] if found else None
