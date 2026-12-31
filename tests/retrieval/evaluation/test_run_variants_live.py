"""The whole path of T9 on the real engine, with vectors that mean nothing.

It proves that the command works and leaves nothing behind. Its scores are never reported.
"""

from __future__ import annotations

import json
import os

import pytest

from careevidence.adapters.search.opensearch import open_opensearch
from careevidence.domain.dataset import DatasetSplit
from careevidence.evaluation.contracts import Origin
from careevidence.retrieval.manifest import EmbeddingSection, load_manifest
from tests.retrieval.builders import HashEncoder
from tests.retrieval.evaluation.artifact import open_artifact
from tests.retrieval.evaluation.quality import PRIMARY
from tests.retrieval.evaluation.run_variants import (
    BASELINE,
    ROOT,
    VARIANTS,
    RunSource,
    as_record,
    run_variants,
)

pytestmark = pytest.mark.integration

URL = f"http://127.0.0.1:{os.environ.get('OPENSEARCH_PORT', '9200')}"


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
    with open_opensearch(URL) as client:
        measured = run_variants(client, encoder, bench, manifests, source)
        left = client.call("GET", "/h3-t9-*/_alias")
    assert left == {}
    assert [run.name for run in measured.runs] == list(VARIANTS)
    assert {(p.baseline, p.unsafe, p.degraded_share) for p in measured.pairs} == {(BASELINE, 0, 0)}
    # 83 primary, 18 by identifier, 18 paraphrased and 29 without an answer.
    assert {len(run.answers) for run in measured.runs} == {148}
    assert all(p.comparisons[PRIMARY].pairs == 83 for p in measured.pairs)
    record = json.loads(json.dumps(as_record(measured, source, DatasetSplit.TRAIN), default=str))
    assert record["origin"] == "simulated"
