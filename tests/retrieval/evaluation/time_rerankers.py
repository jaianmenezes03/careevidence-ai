"""Run step 1 of ADR-031: the speed of R2, alone and with each reranker, at every depth.

git status --porcelain=v2 --branch | uv run --group search --group search-gpu \\
    python -m tests.retrieval.evaluation.time_rerankers MODELS_DIR OUTPUT_DIR
    [--reranker NAME ...] [--device cuda] [--timeout SECONDS]

Run ``uv run poe search-up`` first, on a PC that does nothing else. Every variant gets its own
file as soon as it ends, so a later failure loses nothing. It is never part of the gate, and it
reads no quality number.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass, replace
from itertools import count
from pathlib import Path
from statistics import quantiles

from careevidence.adapters.search.encoder import BGE_BASE_EN, load_encoder
from careevidence.adapters.search.opensearch import open_opensearch
from careevidence.adapters.search.reranker import Device, load_reranker
from careevidence.adapters.search.reranker_candidates import CANDIDATES
from careevidence.domain.bench import BenchCase, QueryChannel
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.validation import require
from careevidence.retrieval.context import SiblingPort
from careevidence.retrieval.contracts import IndexedChunk, SearchQuery
from careevidence.retrieval.index_lifecycle import IndexManifest
from careevidence.retrieval.manifest import RetrievalManifest, build_service, load_manifest
from careevidence.retrieval.ports import EncoderPort, RerankerPort, RetrieverPort
from careevidence.retrieval.scope import PatientSearchScope, PatientSource
from tests.contract.fhir_contract import scope_for
from tests.retrieval.evaluation.artifact import PINNED, open_artifact
from tests.retrieval.evaluation.machine import (
    MachineLoad,
    gpu_memory_mb,
    peak_memory_mb,
    read_cpu,
    watch_load,
)
from tests.retrieval.evaluation.run_variants import (
    BASELINE,
    ROOT,
    RerankerRun,
    committed_code,
    model_folder,
    published_index,
    reranked,
    smoke_query,
)
from tests.retrieval.evaluation.speed import (
    CONCURRENCY,
    DEPTHS,
    DepthRun,
    largest_depth,
    time_depth,
)

INDEX_SIZE = 10_000
THREADS, BATCH_SIZE = 6, 16
IDLE_SECONDS = 10


@dataclass(frozen=True, slots=True)
class SpeedRequest:
    """One question about one chart that fills the largest depth."""

    scope: PatientSearchScope
    text: str


class OncePerText:
    """Encodes equal passages once, so copied charts cost nothing. Queries are never kept."""

    def __init__(self, encoder: EncoderPort) -> None:
        self._encoder = encoder
        self._known: dict[str, tuple[float, ...]] = {}

    @property
    def model_id(self) -> str:
        return self._encoder.model_id

    @property
    def dimension(self) -> int:
        return self._encoder.dimension

    def encode_query(self, text: str) -> tuple[float, ...]:
        return self._encoder.encode_query(text)

    def encode_passages(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        new = [text for text in dict.fromkeys(texts) if text not in self._known]
        if new:
            self._known.update(zip(new, self._encoder.encode_passages(new), strict=True))
        return tuple(self._known[text] for text in texts)


def filled(chunks: Sequence[IndexedChunk], size: int) -> tuple[IndexedChunk, ...]:
    """Add copies of whole charts, each for an invented patient, up to at least this size."""
    require(bool(chunks), "There is no chunk to copy.")
    charts: dict[tuple[str, str], list[IndexedChunk]] = {}
    for item in chunks:
        require(isinstance(item.source, PatientSource), "Only patient charts can be copied.")
        charts.setdefault(_owner(item), []).append(item)
    found = list(chunks)
    copies = ((number, chart) for number in count(1) for chart in charts.values())
    while len(found) < size:
        number, chart = next(copies)
        found += [_copied(item, number) for item in chart]
    return tuple(found)


def _owner(item: IndexedChunk) -> tuple[str, str]:
    assert isinstance(item.source, PatientSource)
    return item.source.tenant_id, item.source.patient_id


def _copy_name(name: str, number: int) -> str:
    return f"{name}_copy{number}" if number else name


def _copied(item: IndexedChunk, number: int) -> IndexedChunk:
    assert isinstance(item.source, PatientSource)
    return IndexedChunk(
        replace(
            item.chunk,
            chunk_id=_copy_name(item.chunk.chunk_id, number),
            parent_id=_copy_name(item.chunk.parent_id, number),
        ),
        replace(item.source, patient_id=_copy_name(item.source.patient_id, number)),
    )


def deep_requests(
    cases: Iterable[BenchCase], chunks: Iterable[IndexedChunk]
) -> tuple[SpeedRequest, ...]:
    """Ask every text question of the charts that fill the largest depth, also in the copies.

    A chart with fewer chunks gives the model less work and would make it look fast.
    """
    owners = {_owner(item) for item in chunks}
    deep = [bench for bench in cases if bench.chart.chunks >= max(DEPTHS)]
    found: list[SpeedRequest] = []
    for number in count():
        before = len(found)
        for bench in deep:
            case = bench.case
            patient_id = _copy_name(case.patient_id, number)
            if (case.tenant_id, patient_id) not in owners:
                continue
            scope = PatientSearchScope(scope_for(patient_id, case.tenant_id), case.as_of)
            found += [
                SpeedRequest(scope, query.text)
                for query in bench.queries
                if query.channel is QueryChannel.TEXT
            ]
        if len(found) == before:
            break
    require(bool(found), "No chart fills the largest depth.")
    return tuple(found)


@dataclass(frozen=True, slots=True)
class SpeedBench:
    """One index and the requests that every variant answers."""

    reader: RetrieverPort[PatientSearchScope]
    siblings: SiblingPort
    index: IndexManifest
    encoder: EncoderPort
    requests: tuple[SpeedRequest, ...]

    def time(self, manifest: RetrievalManifest, reranker: RerankerPort | None = None) -> DepthRun:
        """Time the depth of one variant. A list that does not fill it stops the run."""
        service = build_service(
            manifest,
            self.reader,
            self.siblings,
            index=self.index,
            encoder=self.encoder,
            reranker=reranker,
        )

        def ask(number: int) -> bool:
            request = self.requests[number % len(self.requests)]
            result = service.retrieve(
                request.scope,
                request.text,
                {"query": SearchQuery(request.text)},
                patient=request.scope.patient,
            )
            require(len(result.ranking) == manifest.pool_limit, "A list does not fill the depth.")
            return result.degradation is not None

        return time_depth(manifest.pool_limit, ask)


def depth_manifests(
    base: RetrievalManifest, name: str, reranker: RerankerPort
) -> Iterator[RetrievalManifest]:
    """Give the same variant at every depth of ADR-031."""
    for depth in DEPTHS:
        run = RerankerRun(f"{name}-{depth}", depth, lambda: reranker)
        yield reranked(base, run, reranker)


def depth_record(
    manifest: RetrievalManifest, run: DepthRun, load: MachineLoad
) -> dict[str, object]:
    """Keep every time, so the percentiles can be computed again."""
    return {
        "name": manifest.name,
        "config_sha256": manifest.sha256(),
        "depth": run.depth,
        "is_fast_enough": run.is_fast_enough,
        "p95_ms": round(run.p95_ms, 3),
        "cpu_share": {name: round(share, 3) for name, share in asdict(load).items()},
        "repetitions": [
            {
                "p50_ms": round(item.percentile(0.5), 3),
                "p95_ms": round(item.percentile(0.95), 3),
                "p99_ms": round(item.percentile(0.99), 3),
                "degraded": item.degraded,
                "latencies_ms": [round(ms, 3) for ms in item.latencies_ms],
            }
            for item in run.repetitions
        ],
    }


def token_counts(chunks: Iterable[IndexedChunk]) -> dict[str, float]:
    """Say how long the passages are, because longer ones take the model more time."""
    counts = [item.chunk.token_count for item in chunks]
    cuts = quantiles(counts, n=20)
    return {"median": cuts[9], "p95": cuts[18], "max": max(counts)}


def main(arguments: Sequence[str]) -> None:
    specs = {spec.name: spec for spec in CANDIDATES}
    parser = argparse.ArgumentParser()
    parser.add_argument("models", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reranker", action="append", default=[], choices=sorted(specs))
    parser.add_argument("--device", type=Device, default=Device.CPU)
    parser.add_argument("--timeout", type=float, default=1.0)
    options = parser.parse_args(arguments)
    require(not options.output.exists(), "The output exists. A measurement is never overwritten.")
    code_sha = committed_code(sys.stdin.read())
    with watch_load(read_cpu) as idle:
        time.sleep(IDLE_SECONDS)

    bench = open_artifact(ROOT / "data", (DatasetSplit.TRAIN,))
    chunks = filled(bench.corpus.chunks, INDEX_SIZE)
    requests = deep_requests(bench.cases, chunks)
    base = load_manifest(ROOT / "config" / "retrieval" / f"{BASELINE}.json")
    encoder = OncePerText(
        load_encoder(
            model_folder(options.models, BGE_BASE_EN.name, BGE_BASE_EN.revision), threads=THREADS
        )
    )
    index = IndexManifest.of(chunks)
    common = {
        "schema_version": 1,
        "code_sha": code_sha,
        "bench": asdict(PINNED),
        "index": asdict(index),
        "copied_chunks": len(chunks) - len(bench.corpus.chunks),
        "passage_tokens": token_counts(chunks),
        "different_requests": len(requests),
        "concurrency": CONCURRENCY,
        "encoder": {"model_id": encoder.model_id, "device": Device.CPU.value, "threads": THREADS},
        "host": {"system": platform.platform(), "processor": platform.processor()},
        "cpu_share_before": asdict(idle),
    }
    options.output.mkdir(parents=True)

    def write(name: str, reranker: object, depths: list[dict[str, object]], best: object) -> None:
        memory = {
            "peak_process_mb": round(peak_memory_mb()),
            "gpu_in_use_mb": gpu_memory_mb() if options.device is Device.CUDA else None,
        }
        record = common | {
            "variant": name,
            "reranker": reranker,
            "memory": memory,
            "largest_depth": best,
            "depths": depths,
        }
        path = options.output / f"{name}.json"
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        sys.stdout.write(f"{path}\n")

    url = f"http://127.0.0.1:{os.environ.get('OPENSEARCH_PORT', '9200')}"
    with (
        open_opensearch(url) as client,
        published_index(client, encoder, chunks, smoke_query(bench)) as (_, reader),
    ):
        speed = SpeedBench(reader, reader, index, encoder, requests)
        with watch_load(read_cpu) as load:
            run = speed.time(base)
        write(base.name, None, [depth_record(base, run, load)], None)
        for name in options.reranker:
            spec = specs[name]
            model = load_reranker(
                model_folder(options.models, spec.name, spec.revision),
                spec,
                device=options.device,
                timeout_seconds=options.timeout,
                threads=THREADS,
                batch_size=BATCH_SIZE,
            )
            label = f"r3-{name.rpartition('/')[2].lower()}-{options.device.value}"
            runs, records = [], []
            for manifest in depth_manifests(base, label, model):
                with watch_load(read_cpu) as load:
                    run = speed.time(manifest, model)
                runs.append(run)
                records.append(depth_record(manifest, run, load))
            described = {
                "model_id": model.model_id,
                "device": options.device.value,
                "precision": spec.precision.value,
                "timeout_seconds": options.timeout,
                "threads": THREADS,
                "batch_size": BATCH_SIZE,
            }
            write(label, described, records, largest_depth(runs))
            del model  # before the next one is loaded


if __name__ == "__main__":
    main(sys.argv[1:])
