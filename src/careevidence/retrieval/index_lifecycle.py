"""Build, check, publish, undo and clean search indexes (ADR-030).

Readers follow an alias. A new index is built beside the one in use and takes the alias only
after every check. Operations on one alias must not run at the same time: the caller
serializes them. ``switch`` still refuses to act on a state that has changed.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import batched
from typing import Protocol

from careevidence.domain.errors import DeletionFuseError, UpstreamDataError, UpstreamError
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require, require_aware, require_domain_id
from careevidence.retrieval.contracts import IndexedChunk, Leg, SearchQuery
from careevidence.retrieval.embeddings import EmbeddedChunk, EmbeddingCache, embed_chunks
from careevidence.retrieval.ports import EncoderPort, RetrieverPort
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    PolicySearchScope,
    Source,
)
from careevidence.telemetry.logging import get_logger

MIN_KEPT_SHARE = 0.5
_BATCH = 500
_SMOKE_LIMIT = 50

_log = get_logger("careevidence.retrieval")


@dataclass(frozen=True, slots=True)
class IndexManifest:
    """What an index was built from. The hash covers every chunk and its source version."""

    content_sha256: str
    chunk_count: int
    source_count: int
    splitter_versions: tuple[str, ...]

    @classmethod
    def of(cls, chunks: Sequence[IndexedChunk]) -> IndexManifest:
        rows = sorted(
            [
                item.chunk.chunk_id,
                item.chunk.chunk_hash,
                *_source_version(item.source),
                _content_sha256(item.source),
            ]
            for item in chunks
        )
        return cls(
            content_sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
            chunk_count=len(chunks),
            source_count=len({_source_version(item.source) for item in chunks}),
            splitter_versions=tuple(sorted({item.chunk.splitter_version for item in chunks})),
        )


@dataclass(frozen=True, slots=True)
class Published:
    """The index in use, and the one that a rollback would bring back."""

    live: str | None
    previous: str | None


@dataclass(frozen=True, slots=True)
class SmokeQuery[S: (PatientSearchScope, PolicySearchScope)]:
    """A search that must find one known chunk, on both legs, before an index is published."""

    scope: S
    query: SearchQuery
    expected_chunk_id: str


@dataclass(frozen=True, slots=True)
class Withdrawal:
    """A patient document withdrawn at one moment. Searches before it still see the document."""

    tenant_id: str
    patient_id: str
    document: FhirReference
    at: datetime

    def __post_init__(self) -> None:
        require_domain_id(self.tenant_id)
        require_domain_id(self.patient_id)
        require(self.document.version is None, "A withdrawal covers every version.")
        require_aware(self.at, "at")


class IndexStore[S: (PatientSearchScope, PolicySearchScope)](Protocol):
    """The physical indexes behind one alias."""

    def published(self) -> Published: ...

    def names(self) -> frozenset[str]:
        """Every index of this alias, published or not."""
        ...

    def create(self, build_id: str, manifest: IndexManifest) -> str:
        """Create an empty index and return its name. Fail if the build ID was used."""
        ...

    def add(self, name: str, chunks: Sequence[EmbeddedChunk]) -> None: ...

    def refresh(self, name: str) -> None: ...

    def contents(self, name: str) -> Iterable[IndexedChunk]:
        """Every chunk, read back from the engine."""
        ...

    def reader(self, name: str) -> RetrieverPort[S]:
        """Open one index. Fail if it was made for another schema, source or model."""
        ...

    def switch(self, before: Published, after: Published) -> None:
        """Move both marks in one step, or fail and change nothing if ``before`` is not true."""
        ...

    def withdraw(self, name: str, withdrawal: Withdrawal) -> int:
        """End the document at that moment and return how many chunks changed."""
        ...

    def drop(self, name: str) -> None: ...


class IndexPublisher[S: (PatientSearchScope, PolicySearchScope)]:
    """The only way to change what readers see."""

    def __init__(self, store: IndexStore[S], encoder: EncoderPort, cache: EmbeddingCache) -> None:
        self._store: IndexStore[S] = store
        self._encoder = encoder
        self._cache = cache

    def publish(
        self,
        build_id: str,
        chunks: Sequence[IndexedChunk],
        smoke: Sequence[SmokeQuery[S]],
    ) -> str:
        """Build an index with exactly these chunks and put it in use. Return its name."""
        require(bool(smoke), "At least one smoke query is needed.")
        ids = {item.chunk.chunk_id for item in chunks}
        require(len(ids) == len(chunks), "A chunk can be indexed only once.")
        before = self._store.published()
        self._check_fuse(before.live, chunks)

        name = self._store.create(build_id, IndexManifest.of(chunks))
        try:
            for batch in batched(chunks, _BATCH):
                self._store.add(name, embed_chunks(batch, self._encoder, self._cache))
            self._store.refresh(name)
            self._check_contents(name, chunks)
            self._check_smoke(name, smoke)
        except Exception:
            self._discard(name)
            raise
        # From here on the new index may be in use, so a failure never removes it.
        self._switch(before, Published(live=name, previous=before.live))
        _log.info("index_published", index=name, previous=before.live, chunks=len(chunks))
        return name

    def rollback(self) -> str:
        """Bring the previous index back. It works once, until the next publication."""
        before = self._store.published()
        target = before.previous
        if target is None:
            raise UpstreamDataError("There is no previous index to bring back.")
        self._store.reader(target)  # an index of another model would stop every search
        self._switch(before, Published(live=target, previous=None))
        _log.warning("index_rolled_back", index=target, rejected=before.live)
        return target

    def withdraw(self, withdrawal: Withdrawal) -> int:
        """End a document in the index in use and in the previous one. It can be repeated.

        Without the second, a rollback would bring the document back.
        """
        published = self._store.published()
        names = [name for name in (published.live, published.previous) if name is not None]
        return sum(self._store.withdraw(name, withdrawal) for name in names)

    def prune(self) -> tuple[str, ...]:
        """Remove what is neither in use nor kept for a rollback, such as failed builds."""
        published = self._store.published()
        unused = sorted(self._store.names() - {published.live, published.previous})
        for name in unused:
            self._store.drop(name)
        return tuple(unused)

    def _check_fuse(self, live: str | None, chunks: Sequence[IndexedChunk]) -> None:
        """Stop when a tenant lost most of its sources: the reading failed more likely than not.

        Sources are counted, not chunks, because a new splitter changes every chunk.
        """
        if not chunks:
            raise DeletionFuseError
        if live is None:
            return
        offered = {_source_version(item.source) for item in chunks}
        in_use = (item.source for item in self._store.contents(live))
        known = {_source_version(source): _tenant(source) for source in in_use}
        total = Counter(known.values())
        kept = Counter(tenant for key, tenant in known.items() if key in offered)
        for tenant, count in total.items():
            if kept[tenant] < MIN_KEPT_SHARE * count:
                _log.error("index_fuse_blown", index=live, sources=count, kept=kept[tenant])
                raise DeletionFuseError

    def _check_contents(self, name: str, chunks: Sequence[IndexedChunk]) -> None:
        """Read everything back: the same chunks, sources and dates, no more and no less."""
        waiting = {item.chunk.chunk_id: item for item in chunks}
        for found in self._store.contents(name):
            if waiting.pop(found.chunk.chunk_id, None) != found:
                raise UpstreamDataError("The new index does not hold what was sent.")
        if waiting:
            raise UpstreamDataError("The new index is incomplete.")

    def _check_smoke(self, name: str, smoke: Sequence[SmokeQuery[S]]) -> None:
        reader = self._store.reader(name)
        for check in smoke:
            for leg in Leg:
                hits = reader.search(check.scope, check.query, leg, _SMOKE_LIMIT).hits
                if check.expected_chunk_id not in {hit.item.chunk.chunk_id for hit in hits}:
                    raise UpstreamDataError("A smoke query did not find its chunk.")

    def _switch(self, before: Published, after: Published) -> None:
        """An error can arrive after the engine has already made the change, so look again."""
        try:
            self._store.switch(before, after)
        except UpstreamError:
            if self._store.published() != after:
                raise

    def _discard(self, name: str) -> None:
        """A failure here must not hide the one that stopped the build. ``prune`` tries again."""
        try:
            self._store.drop(name)
        except UpstreamError:
            _log.warning("index_not_discarded", index=name)


def _source_version(source: Source) -> tuple[str, str, str]:
    """Name one version of a document or one section of a policy revision."""
    if isinstance(source, PatientSource):
        return source.tenant_id, source.patient_id, str(source.pointer.reference)
    return source.policy_id, source.revision, source.section


def _content_sha256(source: Source) -> str:
    if isinstance(source, PatientSource):
        return source.pointer.content_sha256
    return source.content_sha256


def _tenant(source: Source) -> str | None:
    return source.tenant_id if isinstance(source, PatientSource) else None
