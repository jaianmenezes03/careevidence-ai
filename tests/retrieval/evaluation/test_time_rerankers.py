"""The corpus, the requests and the record of step 1 of ADR-031, without a model or an engine."""

from __future__ import annotations

import io
import json
import os
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.retrieval.index_lifecycle import IndexManifest
from careevidence.retrieval.manifest import EmbeddingSection, RetrievalManifest, load_manifest
from careevidence.retrieval.scope import PatientSource, Visibility
from tests.retrieval.builders import ExactRetriever, HashEncoder, indexed
from tests.retrieval.evaluation.artifact import BenchArtifact, open_artifact
from tests.retrieval.evaluation.machine import (
    CpuClock,
    MachineLoad,
    peak_memory_mb,
    read_cpu,
    watch_load,
)
from tests.retrieval.evaluation.run_variants import BASELINE, ROOT
from tests.retrieval.evaluation.speed import DEPTHS, REPETITIONS, REQUESTS
from tests.retrieval.evaluation.time_rerankers import (
    INDEX_SIZE,
    OncePerText,
    SpeedBench,
    deep_requests,
    depth_manifests,
    depth_record,
    filled,
    main,
    token_counts,
)


@pytest.fixture(scope="module")
def bench() -> BenchArtifact:
    return open_artifact(ROOT / "data", (DatasetSplit.TRAIN,))


def test_copied_charts_are_whole_and_belong_to_other_patients(bench: BenchArtifact) -> None:
    before = bench.corpus.chunks
    chunks = filled(before, INDEX_SIZE)
    sizes = Counter(patient(item.source) for item in chunks)
    assert chunks[: len(before)] == before
    assert INDEX_SIZE <= len(chunks) < INDEX_SIZE + max(sizes.values())
    assert len({item.chunk.chunk_id for item in chunks}) == len(chunks)
    assert {name for name in sizes if name.endswith("_copy1")}
    assert all(size == sizes[name.partition("_copy")[0]] for name, size in sizes.items())
    owners: dict[str, set[str]] = {}
    for item in chunks:
        owners.setdefault(item.chunk.parent_id, set()).add(patient(item.source))
    assert {len(found) for found in owners.values()} == {1}  # no parent has two patients


def test_a_large_enough_corpus_is_not_copied(bench: BenchArtifact) -> None:
    assert filled(bench.corpus.chunks, 10) == bench.corpus.chunks
    with pytest.raises(ValidationError, match="no chunk"):
        filled((), 10)


def test_every_request_can_fill_the_largest_depth(bench: BenchArtifact) -> None:
    chunks = filled(bench.corpus.chunks, INDEX_SIZE)
    requests = deep_requests(bench.cases, chunks)
    visible = {
        request.scope: sum(
            request.scope.visibility(item.source) in {Visibility.VISIBLE, Visibility.UNDATED}
            for item in chunks
            if patient(item.source) == request.scope.patient.patient_id
        )
        for request in requests
    }
    assert min(visible.values()) >= max(DEPTHS)
    assert any("_copy" in scope.patient.patient_id for scope in visible)
    assert len({(request.scope, request.text) for request in requests}) == len(requests)
    small = [case for case in bench.cases if case.chart.chunks < max(DEPTHS)]
    with pytest.raises(ValidationError, match="No chart"):
        deep_requests(small, chunks)


def patient(source: object) -> str:
    assert isinstance(source, PatientSource)
    return source.patient_id


def test_equal_passages_are_encoded_once_and_queries_always() -> None:
    real = HashEncoder()
    encoder = OncePerText(real)
    first = encoder.encode_passages(["a", "b", "a"])
    assert encoder.encode_passages(["b", "c"])[0] == first[1]
    assert first == HashEncoder().encode_passages(["a", "b", "a"])
    assert real.calls == [["a", "b"], ["c"]]
    assert (encoder.model_id, encoder.dimension) == (real.model_id, real.dimension)
    assert encoder.encode_query("a") == real.encode_query("a")


class Model:
    """Counts what it reads, and fails when asked to."""

    model_id = "fake@1"
    timeout_seconds = 0.5

    def __init__(self, fails: bool = False) -> None:
        self.fails = fails
        self.sizes: set[int] = set()

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        self.sizes.add(len(passages))
        if self.fails:
            raise RuntimeError
        return tuple(map(float, range(len(passages))))


def speed_bench(bench: BenchArtifact) -> tuple[SpeedBench, RetrievalManifest]:
    """One chart in memory, which is enough to time a path."""
    request = deep_requests(bench.cases, bench.corpus.chunks)[0]
    owner = request.scope.patient.patient_id
    chunks = tuple(item for item in bench.corpus.chunks if patient(item.source) == owner)
    encoder, reader = HashEncoder(), ExactRetriever(chunks)
    space = EmbeddingSection(model_id=encoder.model_id, dimension=encoder.dimension)
    base = load_manifest(ROOT / "config" / "retrieval" / f"{BASELINE}.json")
    speed = SpeedBench(reader, reader, IndexManifest.of(chunks), encoder, (request,))
    return speed, base.model_copy(update={"embedding": space})


def test_the_model_reads_exactly_the_depth(bench: BenchArtifact) -> None:
    speed, base = speed_bench(bench)
    model = Model()
    manifests = list(depth_manifests(base, "r3-fake", model))
    assert [m.pool_limit for m in manifests] == list(DEPTHS)
    assert [m.name for m in manifests] == [f"r3-fake-{depth}" for depth in DEPTHS]
    run = speed.time(manifests[-1], model)
    assert (run.depth, model.sizes) == (DEPTHS[-1], {DEPTHS[-1]})
    record = json.loads(json.dumps(depth_record(manifests[-1], run, MachineLoad(0.25, 0.5))))
    assert record["cpu_share"] == {"own": 0.25, "others": 0.5}
    assert record["config_sha256"] == manifests[-1].sha256()
    times = [len(item["latencies_ms"]) for item in record["repetitions"]]
    assert times == [REQUESTS] * REPETITIONS


def test_a_failing_model_is_counted_and_never_fast(bench: BenchArtifact) -> None:
    speed, base = speed_bench(bench)
    model = Model(fails=True)
    run = speed.time(list(depth_manifests(base, "r3-fake", model))[-1], model)
    assert [item.degraded for item in run.repetitions] == [REQUESTS] * REPETITIONS
    assert not run.is_fast_enough


def test_a_list_that_does_not_fill_the_depth_stops_the_run(bench: BenchArtifact) -> None:
    speed, base = speed_bench(bench)
    with pytest.raises(ValidationError, match="does not fill"):
        speed.time(base.model_copy(update={"leg_limit": 5}))


def test_the_length_of_the_passages_is_reported(bench: BenchArtifact) -> None:
    source = bench.corpus.chunks[0].source
    chunks = [indexed(f"c{n}", source, "word " * n) for n in range(1, 101)]
    assert token_counts(chunks) == {"median": 50.5, "p95": pytest.approx(96, abs=1), "max": 100}


def test_the_load_is_split_between_this_process_and_the_others() -> None:
    clocks = iter([CpuClock(100, 1_000, 10), CpuClock(160, 1_100, 30)])
    with watch_load(lambda: next(clocks)) as load:
        pass
    assert (load.own, load.others) == pytest.approx((0.2, 0.4))
    still = CpuClock(1, 1, 1)
    with watch_load(lambda: still) as load:
        pass
    assert load == MachineLoad(0, 0)


@pytest.mark.parametrize("read", [read_cpu, peak_memory_mb])
def test_only_windows_is_read(monkeypatch: pytest.MonkeyPatch, read: object) -> None:
    monkeypatch.setattr(os, "name", "posix")
    assert callable(read)
    with pytest.raises(OSError, match="only on Windows"):
        read()


def test_the_command_refuses_before_it_measures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValidationError, match="never overwritten"):
        main([str(tmp_path), str(tmp_path)])
    new = tmp_path / "new"
    with pytest.raises(SystemExit):
        main([str(tmp_path), str(new), "--reranker", "other/model"])
    monkeypatch.setattr("sys.stdin", io.StringIO("? new.py\n"))
    with pytest.raises(ValidationError, match="Commit the changes"):
        main([str(tmp_path), str(new)])
    assert not new.exists()
