"""Embeddings of indexed chunks: which model made them, who owns them, and when to reuse them."""

from __future__ import annotations

from array import array
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from math import fsum, isfinite, sqrt
from threading import Lock
from typing import Protocol

from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.validation import require, require_sha256
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.ports import EncoderPort
from careevidence.retrieval.scope import PatientSource

_LENGTH_TOLERANCE = 1e-3


@dataclass(frozen=True, slots=True)
class VectorSpace:
    """Vectors can be compared only inside one space. An index holds exactly one."""

    model_id: str
    dimension: int

    def __post_init__(self) -> None:
        require(bool(self.model_id.strip()), "Model ID is mandatory.")
        require(self.dimension >= 1, "Vector dimension must be positive.")

    @classmethod
    def of(cls, encoder: EncoderPort) -> VectorSpace:
        return cls(encoder.model_id, encoder.dimension)


@dataclass(frozen=True, slots=True)
class Embedding:
    """A vector of length 1 in its space. Anything else means a broken model or cache."""

    space: VectorSpace
    values: tuple[float, ...] = field(repr=False)

    def __post_init__(self) -> None:
        if len(self.values) != self.space.dimension or not all(map(isfinite, self.values)):
            raise UpstreamDataError
        if abs(sqrt(fsum(v * v for v in self.values)) - 1) > _LENGTH_TOLERANCE:
            raise UpstreamDataError


@dataclass(frozen=True, slots=True)
class EmbeddedChunk:
    item: IndexedChunk
    embedding: Embedding


@dataclass(frozen=True, slots=True)
class EmbeddingKey:
    """Identity of a cached vector.

    The owner is part of it, so a hit never shows that another patient has the same text.
    Policies are public and have no owner.
    """

    tenant_id: str | None
    patient_id: str | None
    chunk_hash: str
    space: VectorSpace

    def __post_init__(self) -> None:
        require(
            (self.tenant_id is None) == (self.patient_id is None),
            "An embedding belongs to one patient of one tenant, or to nobody.",
        )
        require_sha256(self.chunk_hash)

    @classmethod
    def of(cls, item: IndexedChunk, space: VectorSpace) -> EmbeddingKey:
        source = item.source
        if isinstance(source, PatientSource):
            return cls(source.tenant_id, source.patient_id, item.chunk.chunk_hash, space)
        return cls(None, None, item.chunk.chunk_hash, space)


class EmbeddingCache(Protocol):
    """Keeps vectors by key. Losing one only costs a new call to the encoder."""

    def get_many(self, keys: Iterable[EmbeddingKey]) -> Mapping[EmbeddingKey, Embedding]: ...

    def put_many(self, entries: Mapping[EmbeddingKey, Embedding]) -> None: ...


class InMemoryEmbeddingCache:
    """Bounded cache of one process. The least recently used vector leaves first."""

    def __init__(self, max_entries: int = 20_000) -> None:
        require(max_entries >= 1, "Cache size must be positive.")
        self._max_entries = max_entries
        self._entries: OrderedDict[EmbeddingKey, array[float]] = OrderedDict()
        self._lock = Lock()

    def get_many(self, keys: Iterable[EmbeddingKey]) -> Mapping[EmbeddingKey, Embedding]:
        found: dict[EmbeddingKey, Embedding] = {}
        with self._lock:
            for key in keys:
                values = self._entries.get(key)
                if values is not None:
                    self._entries.move_to_end(key)
                    found[key] = Embedding(key.space, tuple(values))
        return found

    def put_many(self, entries: Mapping[EmbeddingKey, Embedding]) -> None:
        with self._lock:
            for key, embedding in entries.items():
                require(key.space == embedding.space, "The vector belongs to another space.")
                self._entries[key] = array("d", embedding.values)
                self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)


def embed_chunks(
    items: Sequence[IndexedChunk], encoder: EncoderPort, cache: EmbeddingCache
) -> tuple[EmbeddedChunk, ...]:
    """Embed the chunks in the given order. Only what the cache does not have is encoded."""
    space = VectorSpace.of(encoder)
    keys = [EmbeddingKey.of(item, space) for item in items]
    known = dict(cache.get_many(keys))
    missing = {
        key: item.chunk.text for key, item in zip(keys, items, strict=True) if key not in known
    }
    if missing:
        vectors = encoder.encode_passages(list(missing.values()))
        if len(vectors) != len(missing):
            raise UpstreamDataError
        fresh = {key: Embedding(space, v) for key, v in zip(missing, vectors, strict=True)}
        cache.put_many(fresh)
        known.update(fresh)
    embedded = tuple(EmbeddedChunk(item, known[key]) for key, item in zip(keys, items, strict=True))
    require_space(space, embedded)
    return embedded


def require_space(space: VectorSpace, chunks: Iterable[EmbeddedChunk]) -> None:
    """Every index writer calls this first: one foreign vector refuses the whole batch."""
    if any(chunk.embedding.space != space for chunk in chunks):
        raise ValidationError("Vectors of another model or dimension cannot enter this index.")
