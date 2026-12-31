"""The whole path of T9 on the real engine, with vectors that mean nothing.

It proves that the command works and leaves nothing behind. Its scores are never reported.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence

import pytest

from careevidence.adapters.search.opensearch import open_opensearch
from careevidence.domain.dataset import DatasetSplit
from careevidence.evaluation.contracts import Origin
from careevidence.retrieval.index_lifecycle import IndexManifest
from careevidence.retrieval.manifest import EmbeddingSection, load_manifest
from tests.retrieval.builders import HashEncoder
from tests.retrieval.evaluation.artifact import open_artifact
from tests.retrieval.evaluation.quality import POOL_CEILING, PRIMARY
from tests.retrieval.evaluation.run_variants import (
    BASELINE,
    ROOT,
    VARIANTS,
    RerankerRun,
    RunSource,
    as_record,
    published_index,
    run_variants,
    smoke_query,
)
from tests.retrieval.evaluation.time_rerankers import (
    INDEX_SIZE,
    SpeedBench,
    deep_requests,
    depth_manifests,
    filled,
)

pytestmark = pytest.mark.integration

URL = f"http://127.0.0.1:{os.environ.get('OPENSEARCH_PORT', '9200')}"


class ByLength:
    """Orders passages by their length, which means nothing."""

    model_id = "length@1"
    timeout_seconds = 1.0

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        return tuple(float(len(passage)) for passage in passages)


def test_every_variant_answers_the_bench_on_the_engine() -> None:
    encoder = HashEncoder(dimension=32)
    space = EmbeddingSection(model_id=encoder.model_id, dimension=encoder.dimension)
    manifests = [
        load_manifest(ROOT / "config" / "retrieval" / f"{name}.json").model_copy(
            update={"embedding": space}
        )
        for name in VARIANTS
    ]
    bench = open_artifact(ROOT / "data", (DatasetSplit.TRAIN,))
    source = RunSource(Origin.SIMULATED, "0" * 40)
    extra = RerankerRun("r3-length", 20, ByLength)
    with open_opensearch(URL) as client:
        measured = run_variants(client, encoder, bench, manifests, source, [extra])
        left = client.call("GET", "/h3-t9-*/_alias")
    assert left == {}
    assert [run.name for run in measured.runs] == [*VARIANTS, extra.name]
    assert {(p.baseline, p.unsafe, p.degraded_share) for p in measured.pairs} == {(BASELINE, 0, 0)}
    # 83 primary, 18 by identifier, 18 paraphrased and 29 without an answer.
    assert {len(run.answers) for run in measured.runs} == {148}
    assert all(p.comparisons[PRIMARY].pairs == 83 for p in measured.pairs)
    base, last = measured.runs[-2:]
    for before, after in zip(base.answers, last.answers, strict=True):
        # The same first 20 places in another order, so what they hold cannot grow.
        found, kept = before.scores[POOL_CEILING].value, after.scores[POOL_CEILING].value
        assert (found is None) == (kept is None)
        assert found is None or kept is None or kept <= found
    record = json.loads(json.dumps(as_record(measured, source, DatasetSplit.TRAIN), default=str))
    assert record["origin"] == "simulated"


def test_every_depth_is_filled_on_an_index_of_the_target_size() -> None:
    """The times belong to a CI machine and mean nothing, so only the path is checked."""
    encoder, model = HashEncoder(dimension=32), ByLength()
    space = EmbeddingSection(model_id=encoder.model_id, dimension=encoder.dimension)
    base = load_manifest(ROOT / "config" / "retrieval" / f"{BASELINE}.json").model_copy(
        update={"embedding": space}
    )
    bench = open_artifact(ROOT / "data", (DatasetSplit.TRAIN,))
    chunks = filled(bench.corpus.chunks, INDEX_SIZE)
    requests = deep_requests(bench.cases, chunks)
    with (
        open_opensearch(URL) as client,
        published_index(client, encoder, chunks, smoke_query(bench)) as (_, reader),
    ):
        speed = SpeedBench(reader, reader, IndexManifest.of(chunks), encoder, requests)
        for manifest in depth_manifests(base, "r3-length", model):
            run = speed.time(manifest, model)
            assert [item.degraded for item in run.repetitions] == [0, 0, 0]
