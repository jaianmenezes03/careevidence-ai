"""Retrieval variants read from ``config/retrieval/``, and what they refuse to run with."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from careevidence.adapters.search.encoder import BGE_BASE_EN
from careevidence.adapters.search.opensearch_documents import (
    SCHEMA_VERSION,
    VECTOR,
    IndexKind,
    index_body,
)
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.ingestion.chunking import SplitterConfig
from careevidence.retrieval.context import ContextConfig
from careevidence.retrieval.contracts import Leg, SearchQuery
from careevidence.retrieval.embeddings import VectorSpace
from careevidence.retrieval.index_lifecycle import IndexManifest
from careevidence.retrieval.manifest import RetrievalManifest, build_service, load_manifest
from careevidence.retrieval.scope import FILTER_VERSION, PatientSearchScope, PatientSource
from careevidence.retrieval.service import RetrievalConfig, RetrievalResult, RetrievalService
from tests.retrieval.builders import ExactRetriever, HashEncoder, indexed, pointer

CONFIG = Path(__file__).parents[2] / "config" / "retrieval"
LEGS = {
    "r0-bm25": (Leg.LEXICAL,),
    "r1-dense": (Leg.DENSE,),
    "r2-hybrid": (Leg.LEXICAL, Leg.DENSE),
}
NOW = datetime(2026, 6, 1, tzinfo=UTC)
PATIENT = FhirScope("actor", "tenant_a", "patient_1")
SOURCE = PatientSource("tenant_a", "patient_1", pointer("doc.1", 1, NOW, NOW), "letter")
CHUNKS = [indexed("a", SOURCE), indexed("b", SOURCE, "imaging report")]
RERANKED = {"reranker": {"model_id": "model@1", "timeout_seconds": 1.5}}
INDEX = IndexManifest("0" * 64, 2, 1, (SplitterConfig().version,))


class FakeReranker:
    def __init__(self, model_id: str, timeout_seconds: float = 1.5) -> None:
        self.model_id = model_id
        self.timeout_seconds = timeout_seconds

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        return tuple(float(place) for place, _ in enumerate(passages))


def content(name: str = "r2-hybrid") -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((CONFIG / f"{name}.json").read_text(encoding="utf-8"))
    return loaded


def written(directory: Path, value: object, name: str = "r2-hybrid") -> Path:
    path = directory / f"{name}.json"
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
    return path


def build(
    manifest: RetrievalManifest,
    *,
    index: IndexManifest = INDEX,
    encoder: HashEncoder | None = None,
    reranker: FakeReranker | None = None,
) -> RetrievalService[PatientSearchScope]:
    engine: ExactRetriever[PatientSearchScope] = ExactRetriever(CHUNKS)
    encoder = encoder or HashEncoder(BGE_BASE_EN.model_id, BGE_BASE_EN.dimension)
    return build_service(manifest, engine, engine, index=index, encoder=encoder, reranker=reranker)


def ask(service: RetrievalService[PatientSearchScope]) -> RetrievalResult:
    return service.retrieve(
        PatientSearchScope(PATIENT, NOW),
        "signed referral",
        {"form": SearchQuery("signed referral")},
        patient=PATIENT,
    )


def test_every_file_is_a_known_variant() -> None:
    assert {path.stem for path in CONFIG.iterdir()} == set(LEGS)


@pytest.mark.parametrize("name", LEGS)
def test_a_variant_names_what_the_code_really_uses(name: str) -> None:
    manifest = load_manifest(CONFIG / f"{name}.json")
    space = VectorSpace(manifest.embedding.model_id, manifest.embedding.dimension)
    assert space == VectorSpace(BGE_BASE_EN.model_id, BGE_BASE_EN.dimension)
    assert manifest.splitter_version == SplitterConfig().version
    assert manifest.filter_version == FILTER_VERSION
    assert (manifest.index.engine, manifest.index.schema_version) == ("opensearch", SCHEMA_VERSION)
    for kind in IndexKind:
        method = index_body(kind, space)["mappings"]["properties"][VECTOR]["method"]
        assert (method["name"], method["parameters"]) == (
            "hnsw",
            {"m": manifest.index.hnsw_m, "ef_construction": manifest.index.hnsw_ef_construction},
        )


@pytest.mark.parametrize("name", LEGS)
def test_the_variants_differ_only_in_name_and_legs(name: str) -> None:
    manifest = load_manifest(CONFIG / f"{name}.json")
    assert manifest.config() == RetrievalConfig(legs=LEGS[name])
    assert manifest.reranker is None
    assert content(name) | {"name": "", "legs": []} == content() | {"name": "", "legs": []}


def test_every_setting_reaches_the_service_configuration(tmp_path: Path) -> None:
    changed = content() | {
        "leg_limit": 7,
        "pool_limit": 6,
        "fusion": {"method": "rrf", "rank_constant": 5},
        "context": {"max_chunks": 4, "max_tokens": 300, "max_per_source": 2, "neighbours": 1},
    }
    assert load_manifest(written(tmp_path, changed)).config() == RetrievalConfig(
        leg_limit=7,
        pool_limit=6,
        rank_constant=5,
        context=ContextConfig(max_chunks=4, max_tokens=300, max_per_source=2, neighbours=1),
    )


def test_the_hash_follows_the_meaning_and_not_the_layout(tmp_path: Path) -> None:
    original = load_manifest(CONFIG / "r2-hybrid.json").sha256()
    canonical = json.dumps(content(), sort_keys=True, separators=(",", ":"))
    assert original == hashlib.sha256(canonical.encode()).hexdigest()
    reordered = dict(reversed(content().items()))
    assert load_manifest(written(tmp_path, reordered)).sha256() == original
    changed = content() | {"pool_limit": 49}
    assert load_manifest(written(tmp_path, changed)).sha256() != original


@pytest.mark.parametrize(
    "change",
    [
        {"surprise": 1},
        {"schema_version": 2},
        {"leg_limit": "50"},
        {"leg_limit": 0},
        {"embedding": {"model_id": "model@1", "dimension": 0}},
        {"legs": []},
        {"legs": ["dense", "dense"]},
        {"legs": ["graph"]},
        {"fusion": {"method": "cosine", "rank_constant": 60}},
        {"reranker": {"model_id": "model@1"}},
        {"reranker": {"model_id": "model@1", "timeout_seconds": 0}},
        {"reranker": {"model_id": "model@1", "timeout_seconds": float("nan")}},
        {"reranker": {"model_id": "model@1", "timeout_seconds": float("inf")}},
    ],
)
def test_an_invalid_value_is_refused(tmp_path: Path, change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        load_manifest(written(tmp_path, content() | change))


@pytest.mark.parametrize("field", content())
def test_a_missing_field_is_refused_with_its_place(tmp_path: Path, field: str) -> None:
    value = content()
    del value[field]
    with pytest.raises(ValidationError, match=f"at {field}: "):
        load_manifest(written(tmp_path, value))


@pytest.mark.parametrize("text", ["", "[", "[" * 100_000, '{"name": "a", "name": "b"}'])
def test_an_unreadable_file_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError, match="not readable"):
        load_manifest(written(tmp_path, text))


def test_a_missing_file_or_another_file_name_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="not readable"):
        load_manifest(tmp_path / "r2-hybrid.json")
    with pytest.raises(ValidationError, match="name of its file"):
        load_manifest(written(tmp_path, content(), "r9-other"))


def test_a_variant_runs_with_its_own_legs() -> None:
    service = build(load_manifest(CONFIG / "r0-bm25.json"))
    result = ask(service)
    legs = {
        place.leg
        for found in result.ranking
        for finding in found.pooled.found_by
        for place in finding.candidate.placements
    }
    assert legs == {Leg.LEXICAL}


@pytest.mark.parametrize(
    ("parts", "message"),
    [
        ({"encoder": HashEncoder("other@1", 768)}, "another encoder"),
        ({"encoder": HashEncoder(BGE_BASE_EN.model_id, 4)}, "another encoder"),
        ({"index": IndexManifest("0" * 64, 2, 1, ("old",))}, "another splitter"),
        (
            {"index": IndexManifest("0" * 64, 2, 1, ("old", SplitterConfig().version))},
            "another splitter",
        ),
        ({"reranker": FakeReranker("surprise@1")}, "another reranker"),
    ],
)
def test_parts_that_the_manifest_does_not_name_are_refused(
    parts: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        build(load_manifest(CONFIG / "r2-hybrid.json"), **parts)


def test_a_manifest_of_other_filters_is_refused(tmp_path: Path) -> None:
    manifest = load_manifest(written(tmp_path, content() | {"filter_version": FILTER_VERSION + 1}))
    with pytest.raises(ValidationError, match="scope filters"):
        build(manifest)


def test_the_named_reranker_is_mandatory_and_used(tmp_path: Path) -> None:
    manifest = load_manifest(written(tmp_path, content() | RERANKED))
    result = ask(build(manifest, reranker=FakeReranker("model@1")))
    assert (result.reranker_id, result.degradation) == ("model@1", None)
    for wrong in (None, FakeReranker("model@2")):
        with pytest.raises(ValidationError, match="another reranker"):
            build(manifest, reranker=wrong)


def test_another_time_limit_is_refused_and_changes_the_hash(tmp_path: Path) -> None:
    manifest = load_manifest(written(tmp_path, content() | RERANKED))
    with pytest.raises(ValidationError, match="another time limit"):
        build(manifest, reranker=FakeReranker("model@1", timeout_seconds=2.0))
    slower = {"reranker": {"model_id": "model@1", "timeout_seconds": 2.0}}
    assert load_manifest(written(tmp_path, content() | slower)).sha256() != manifest.sha256()


@pytest.mark.parametrize("name", LEGS)
def test_a_result_names_the_manifest_that_made_it(name: str) -> None:
    manifest = load_manifest(CONFIG / f"{name}.json")
    assert ask(build(manifest)).config_sha256 == manifest.sha256()
