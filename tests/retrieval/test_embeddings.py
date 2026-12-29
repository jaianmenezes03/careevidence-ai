"""Embedding cache keys, reuse, and the rule that an index holds one vector space."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from math import nan

import pytest

from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.embeddings import (
    EmbeddedChunk,
    Embedding,
    EmbeddingKey,
    InMemoryEmbeddingCache,
    VectorSpace,
    embed_chunks,
    require_space,
)
from careevidence.retrieval.scope import PatientSource, PolicySource
from tests.retrieval.builders import HashEncoder, indexed, pointer, sha

NOW = datetime(2026, 6, 1, tzinfo=UTC)
SOURCE = PatientSource("tenant_a", "patient_1", pointer("doc.1", 1, NOW, NOW), "letter")
POLICY = PolicySource("policy_1", "r1", "s1", sha("policy"), NOW)
SPACE = VectorSpace("model@1", 2)
A, B, C = (indexed(f"chunk_{n}", SOURCE, f"text {n}") for n in "abc")


def test_a_second_run_encodes_only_what_is_new() -> None:
    encoder, cache = HashEncoder(), InMemoryEmbeddingCache()
    first = embed_chunks([A, B], encoder, cache)
    second = embed_chunks([C, B, A], encoder, cache)
    assert encoder.calls == [["text a", "text b"], ["text c"]]
    assert [e.item for e in second] == [C, B, A]
    assert (second[2], second[1]) == first
    assert second[0].embedding.values == HashEncoder().encode_passages(["text c"])[0]


def test_equal_chunks_of_one_patient_are_encoded_once() -> None:
    encoder = HashEncoder()
    twin = replace(A, source=replace(SOURCE, pointer=pointer("doc.1", 2, NOW, NOW)))
    found = embed_chunks([A, twin], encoder, InMemoryEmbeddingCache())
    assert encoder.calls == [["text a"]]
    assert found[0].embedding == found[1].embedding


@pytest.mark.security
@pytest.mark.parametrize(
    ("item", "encoder"),
    [
        (replace(A, source=replace(SOURCE, patient_id="patient_2")), HashEncoder()),
        (replace(A, source=replace(SOURCE, tenant_id="tenant_b")), HashEncoder()),
        (replace(A, source=POLICY), HashEncoder()),
        (replace(A, chunk=replace(A.chunk, chunk_hash=sha("other"))), HashEncoder()),
        (A, HashEncoder(model_id="hash@2")),
        (A, HashEncoder(dimension=8)),
    ],
)
def test_any_change_of_the_key_forces_a_new_embedding(
    item: IndexedChunk, encoder: HashEncoder
) -> None:
    cache = InMemoryEmbeddingCache()
    embed_chunks([A], HashEncoder(), cache)
    embed_chunks([item], encoder, cache)
    assert encoder.calls == [["text a"]]


def test_an_encoder_with_a_missing_answer_is_refused() -> None:
    class Short(HashEncoder):
        def encode_passages(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
            return super().encode_passages(texts)[1:]

    with pytest.raises(UpstreamDataError):
        embed_chunks([A, B], Short(), InMemoryEmbeddingCache())


@pytest.mark.parametrize("values", [(1.0,), (1.0, 0.0, 0.0), (nan, 1.0), (1.0, 1.0), (0.0, 0.0)])
def test_only_unit_vectors_of_the_right_size_are_embeddings(values: tuple[float, ...]) -> None:
    with pytest.raises(UpstreamDataError):
        Embedding(SPACE, values)


def test_vectors_of_another_space_cannot_enter_an_index() -> None:
    mine = EmbeddedChunk(A, Embedding(SPACE, (1.0, 0.0)))
    require_space(SPACE, [mine])
    for other in (VectorSpace("model@2", 2), VectorSpace("model@1", 3)):
        with pytest.raises(ValidationError):
            require_space(other, [mine])


def test_a_cache_that_returns_another_space_is_refused() -> None:
    class Stale(InMemoryEmbeddingCache):
        def get_many(self, keys: object) -> dict[EmbeddingKey, Embedding]:
            key = EmbeddingKey.of(A, VectorSpace.of(HashEncoder()))
            return {key: Embedding(SPACE, (1.0, 0.0))}

    with pytest.raises(ValidationError):
        embed_chunks([A], HashEncoder(), Stale())


def test_the_cache_drops_the_least_recently_used_vector() -> None:
    cache = InMemoryEmbeddingCache(max_entries=2)
    keys = [EmbeddingKey.of(item, SPACE) for item in (A, B, C)]
    vector = Embedding(SPACE, (0.6, 0.8))
    cache.put_many({keys[0]: vector, keys[1]: vector})
    assert cache.get_many(keys[:1]) == {keys[0]: vector}
    cache.put_many({keys[2]: vector})
    assert set(cache.get_many(keys)) == {keys[0], keys[2]}
    with pytest.raises(ValidationError):
        cache.put_many({keys[0]: Embedding(VectorSpace("model@2", 2), (0.6, 0.8))})


def test_invalid_keys_and_sizes_are_refused() -> None:
    for build in (
        lambda: EmbeddingKey("tenant_a", None, sha("x"), SPACE),
        lambda: EmbeddingKey(None, "patient_1", sha("x"), SPACE),
        lambda: EmbeddingKey(None, None, "x", SPACE),
        lambda: VectorSpace(" ", 2),
        lambda: VectorSpace("model@1", 0),
        lambda: InMemoryEmbeddingCache(0),
    ):
        with pytest.raises(ValidationError):
            build()
