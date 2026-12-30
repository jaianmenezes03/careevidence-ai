"""Retrieval variants as versioned data, read from ``config/retrieval/`` (ADR-018).

A manifest names everything that decides a ranking. A service is only built from one when the
models, the index and the filters that will run are the ones it names.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require
from careevidence.retrieval.context import ContextConfig, SiblingPort
from careevidence.retrieval.contracts import Leg
from careevidence.retrieval.embeddings import VectorSpace
from careevidence.retrieval.index_lifecycle import IndexManifest
from careevidence.retrieval.ports import EncoderPort, RerankerPort, RetrieverPort
from careevidence.retrieval.scope import FILTER_VERSION, PatientSearchScope, PolicySearchScope
from careevidence.retrieval.service import RetrievalConfig, RetrievalService

type Name = Annotated[str, Field(min_length=1, max_length=200)]
type Size = Annotated[int, Field(ge=1)]


class _Section(BaseModel):
    """No default, no coercion and no unknown field, so a file always says everything."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)


class EmbeddingSection(_Section):
    model_id: Name
    dimension: Size


class IndexSection(_Section):
    """Settings of the engine. The adapter fixes them, and a test keeps both equal."""

    engine: Name
    schema_version: Size
    hnsw_m: Size
    hnsw_ef_construction: Size


class FusionSection(_Section):
    method: Literal["rrf"]
    rank_constant: Size


class RerankerSection(_Section):
    """The time limit decides which requests keep the fused order, so it is part of a variant."""

    model_id: Name
    timeout_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)]


class ContextSection(_Section):
    max_chunks: Size
    max_tokens: Size
    max_per_source: Size | None
    neighbours: Annotated[int, Field(ge=0)]


class RetrievalManifest(_Section):
    """One variant. ``sha256`` is its identity in reports and runs."""

    schema_version: Literal[1]
    name: Name
    splitter_version: Name
    filter_version: Size
    embedding: EmbeddingSection
    index: IndexSection
    legs: tuple[Leg, ...]
    leg_limit: Size
    pool_limit: Size
    fusion: FusionSection
    reranker: RerankerSection | None
    context: ContextSection

    @model_validator(mode="after")
    def _check(self) -> Self:
        self.config()
        return self

    def config(self) -> RetrievalConfig:
        return RetrievalConfig(
            legs=self.legs,
            leg_limit=self.leg_limit,
            pool_limit=self.pool_limit,
            rank_constant=self.fusion.rank_constant,
            context=ContextConfig(**self.context.model_dump()),
        )

    def sha256(self) -> str:
        """Hash the meaning of the manifest. Layout and key order do not change it."""
        text = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode()).hexdigest()


def load_manifest(path: Path) -> RetrievalManifest:
    """Read one variant, or fail with the place of the first error."""
    try:
        content = json.loads(path.read_bytes(), object_pairs_hook=_unique_keys)
        manifest = RetrievalManifest.model_validate_json(json.dumps(content))
    except PydanticValidationError as error:
        first = error.errors(include_input=False, include_url=False)[0]
        place = "/".join(map(str, first["loc"])) or "manifest"
        raise ValidationError(f"Invalid retrieval manifest at {place}: {first['msg']}.") from None
    except (OSError, ValueError, RecursionError) as error:
        name = type(error).__name__
        raise ValidationError(f"The retrieval manifest is not readable: {name}.") from None
    require(manifest.name == path.stem, "A retrieval manifest must have the name of its file.")
    return manifest


def build_service[S: (PatientSearchScope, PolicySearchScope)](
    manifest: RetrievalManifest,
    retriever: RetrieverPort[S],
    siblings: SiblingPort,
    *,
    index: IndexManifest,
    encoder: EncoderPort,
    reranker: RerankerPort | None = None,
) -> RetrievalService[S]:
    """Build the variant, or refuse parts that it does not name.

    ``index`` and ``encoder`` are the ones behind ``retriever``, which checks by itself that
    they fit each other.
    """
    embedding = VectorSpace(manifest.embedding.model_id, manifest.embedding.dimension)
    require(manifest.filter_version == FILTER_VERSION, "The manifest names other scope filters.")
    require(VectorSpace.of(encoder) == embedding, "The manifest names another encoder.")
    require(
        index.splitter_versions == (manifest.splitter_version,),
        "The manifest names another splitter than the one of the index.",
    )
    named = manifest.reranker
    require(
        (None if reranker is None else reranker.model_id)
        == (None if named is None else named.model_id),
        "The manifest names another reranker.",
    )
    require(
        reranker is None or named is None or reranker.timeout_seconds == named.timeout_seconds,
        "The manifest names another time limit for the reranker.",
    )
    return RetrievalService(
        retriever,
        siblings,
        reranker=reranker,
        config=manifest.config(),
        config_sha256=manifest.sha256(),
    )


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """The standard parser keeps the last of two equal keys, which could hide the real value."""
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate key")
    return record
