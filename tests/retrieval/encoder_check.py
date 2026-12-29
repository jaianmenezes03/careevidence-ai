"""Run the real encoder once and print what was observed. It is never part of the gate.

uv run --isolated --group search python -m tests.retrieval.encoder_check MODEL_DIR [REFERENCE]

REFERENCE is a JSON file with ``query``, ``passages`` and the vectors another runtime gave.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from time import perf_counter

from careevidence.adapters.search.encoder import BGE_BASE_EN, load_encoder
from careevidence.ingestion.corpus import load_corpus
from careevidence.retrieval.embeddings import InMemoryEmbeddingCache, embed_chunks
from tests.contract.fhir_contract import FIXTURE_DIR
from tests.retrieval.builders import fixture_chunks


def say(line: str) -> None:
    sys.stdout.write(f"{line}\n")


def cosine(left: tuple[float, ...], right: tuple[float, ...] | list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


def main(directory: Path, reference: Path | None) -> None:
    started = perf_counter()
    encoder = load_encoder(directory, BGE_BASE_EN)
    say(f"model {encoder.model_id}, loaded in {perf_counter() - started:.1f} s")

    items = fixture_chunks(load_corpus(FIXTURE_DIR / "fhir"))
    cache = InMemoryEmbeddingCache()
    for run in ("first", "cached"):
        started = perf_counter()
        embedded = embed_chunks(items, encoder, cache)
        say(f"{run} run: {len(embedded)} H1 chunks in {perf_counter() - started:.2f} s")
    alone = encoder.encode_passages([items[0].chunk.text])[0]
    say(f"alone and in a batch, cosine {cosine(alone, embedded[0].embedding.values):.6f}")

    if reference is not None:
        expected = json.loads(reference.read_text(encoding="utf-8"))
        vectors = encoder.encode_passages(expected["passages"])
        pairs = [(encoder.encode_query(expected["query"]), expected["query_vector"])]
        pairs += list(zip(vectors, expected["passage_vectors"], strict=True))
        say(f"lowest cosine with the reference: {min(cosine(a, b) for a, b in pairs):.6f}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
