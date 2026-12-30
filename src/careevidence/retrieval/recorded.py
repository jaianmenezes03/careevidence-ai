"""Results of past searches, one file for each case, query and variant.

A file is data that a real run wrote. It is only accepted when the variant it names still has
the same content, so an old ranking is never shown as the result of an edited variant.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require
from careevidence.retrieval.contracts import Leg
from careevidence.retrieval.manifest import RetrievalManifest, load_manifest

type Name = Annotated[str, Field(min_length=1, max_length=200)]
type Text = Annotated[str, Field(min_length=1)]
type Size = Annotated[int, Field(ge=1)]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)


class RecordedInputs(_Section):
    """What must be equal before two rankings can be compared."""

    case_id: Name
    query_id: Name
    query_text: Text = Field(repr=False)
    as_of: AwareDatetime
    backend: Name
    index_version: Name
    splitter_version: Name
    filter_version: Size
    pool_limit: Size


class RecordedCandidate(_Section):
    """``score`` is null when it was not recorded, never zero."""

    chunk_id: Name
    rank: Size
    score: Annotated[float, Field(allow_inf_nan=False)] | None
    source_id: Name
    source_title: Text | None = Field(repr=False)
    source_version: Name
    quote: Text = Field(repr=False)


class RecordedResult(_Section):
    """One ranking of one variant. The owner decides who may see it and is never served."""

    schema_version: Literal[1]
    tenant_id: Name
    patient_id: Name
    inputs: RecordedInputs
    variant: Name
    config_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    legs: Annotated[tuple[Leg, ...], Field(min_length=1)]
    reranker_id: Name | None
    score_method: Literal["rrf", "reranker"]
    candidates: tuple[RecordedCandidate, ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        ranks = [item.rank for item in self.candidates]
        if ranks != list(range(1, len(ranks) + 1)):
            raise ValueError("ranks must go from 1 without a gap")
        if len({item.chunk_id for item in self.candidates}) != len(ranks):
            raise ValueError("a passage is repeated")
        if len(ranks) > self.inputs.pool_limit:
            raise ValueError("more passages than the pool limit")
        if self.score_method == "reranker" and self.reranker_id is None:
            raise ValueError("scores of a reranker need its ID")
        return self

    @property
    def key(self) -> tuple[str, str, str]:
        return self.inputs.case_id, self.inputs.query_id, self.variant


def load_recorded_results(results: Path, variants: Path) -> tuple[RecordedResult, ...]:
    """Read every result, or fail on the first that cannot be trusted. No folder means none."""
    manifests = {m.name: m for m in map(load_manifest, sorted(variants.glob("*.json")))}
    loaded = tuple(_load(path, manifests) for path in sorted(results.glob("*.json")))
    _require_consistent(loaded)
    return loaded


def _load(path: Path, manifests: dict[str, RetrievalManifest]) -> RecordedResult:
    try:
        result = RecordedResult.model_validate_json(path.read_bytes())
        json.loads(path.read_bytes(), object_pairs_hook=_unique_keys)
    except PydanticValidationError as error:
        first = error.errors(include_input=False, include_url=False)[0]
        place = "/".join(map(str, first["loc"])) or "result"
        raise ValidationError(f"Invalid recorded result at {place}: {first['msg']}.") from None
    except (OSError, ValueError, RecursionError) as error:
        name = type(error).__name__
        raise ValidationError(f"A recorded result is not readable: {name}.") from None
    manifest = manifests.get(result.variant)
    require(manifest is not None, "A recorded result names an unknown variant.")
    if manifest is not None:
        _require_same_variant(result, manifest)
    return result


def _require_same_variant(result: RecordedResult, manifest: RetrievalManifest) -> None:
    reranker = None if manifest.reranker is None else manifest.reranker.model_id
    recorded = (
        result.config_sha256,
        result.legs,
        result.reranker_id,
        result.inputs.backend,
        result.inputs.splitter_version,
        result.inputs.filter_version,
        result.inputs.pool_limit,
    )
    current = (
        manifest.sha256(),
        manifest.legs,
        reranker,
        manifest.index.engine,
        manifest.splitter_version,
        manifest.filter_version,
        manifest.pool_limit,
    )
    require(recorded == current, "A recorded result differs from its variant.")


def _require_consistent(results: Iterable[RecordedResult]) -> None:
    keys: set[tuple[str, str, str]] = set()
    owners: dict[str, tuple[str, str]] = {}
    queries: dict[tuple[str, str], str] = {}
    for result in results:
        case_id, query_id, _ = result.key
        require(result.key not in keys, "A result was recorded twice.")
        keys.add(result.key)
        owner = (result.tenant_id, result.patient_id)
        require(owners.setdefault(case_id, owner) == owner, "A case has two owners.")
        text = result.inputs.query_text
        require(queries.setdefault((case_id, query_id), text) == text, "A query has two texts.")


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result
