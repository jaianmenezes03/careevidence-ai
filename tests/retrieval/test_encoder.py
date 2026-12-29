"""The encoder around its model runtime: pinned files, prefix, batches, order and failures.

The runtime is a fake. ``encoder_check.py`` runs the real model, outside the gate.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from math import inf, nan
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from careevidence.adapters.search.encoder import (
    BGE_BASE_EN,
    EncoderSpec,
    TextEncoder,
    Tokens,
    load_encoder,
    verified_files,
)
from careevidence.domain.errors import (
    UpstreamDataError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.retrieval.ports import EncoderPort
from tests.retrieval.builders import sha

SPEC = EncoderSpec(
    name="test/model",
    revision="r1",
    dimension=2,
    max_tokens=5,
    query_prefix="find: ",
    model_file="onnx/model.onnx",
    model_sha256=sha("model"),
    vocabulary_file="tokenizer.json",
    vocabulary_sha256=sha("tokenizer"),
)


class FakeModel:
    """One token per character. The vector names the text by its length and first letter."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.batches: list[list[int]] = []

    def tokenize(self, texts: Sequence[str]) -> Sequence[Tokens]:
        self.texts += texts
        limit = SPEC.max_tokens
        return [Tokens(tuple(map(ord, t[:limit])), len(t) > limit) for t in texts]

    def first_token_vectors(self, batch: Sequence[Tokens]) -> Sequence[Sequence[float]]:
        self.batches.append([len(t.ids) for t in batch])
        return [[float(len(t.ids)), float(t.ids[0])] for t in batch]


def unit(length: int, first: str) -> tuple[float, float]:
    size = (length**2 + ord(first) ** 2) ** 0.5
    return length / size, ord(first) / size


def test_only_queries_get_the_prefix() -> None:
    model = FakeModel()
    encoder: EncoderPort = TextEncoder(replace(SPEC, max_tokens=50), model)
    encoder.encode_query("abc")
    encoder.encode_passages(["abc"])
    assert model.texts == ["find: abc", "abc"]


def test_batches_go_by_length_and_results_keep_the_given_order() -> None:
    model = FakeModel()
    texts = ["dddd", "a", "ccc", "bb", "eeeee"]
    vectors = TextEncoder(SPEC, model, batch_size=2).encode_passages(texts)
    assert model.batches == [[1, 2], [3, 4], [5]]
    assert vectors == tuple(pytest.approx(unit(len(t), t[0])) for t in texts)


def test_no_text_gives_no_vector() -> None:
    model = FakeModel()
    assert TextEncoder(SPEC, model).encode_passages([]) == ()
    assert model.batches == []


def test_a_cut_text_is_reported_without_its_content() -> None:
    encoder = TextEncoder(SPEC, FakeModel())
    with capture_logs() as logs:
        encoder.encode_passages(["short", "secret text"])
    assert logs == [
        {
            "event": "encoder_input_truncated",
            "log_level": "warning",
            "kind": "passage",
            "truncated": 1,
            "total": 2,
            "max_tokens": 5,
            "model_id": SPEC.model_id,
        }
    ]
    with capture_logs() as logs:
        encoder.encode_passages(["short"])
    assert logs == []


@pytest.mark.parametrize(
    "answer",
    [[], [[1.0, 0.0]] * 2, [[1.0]], [[1.0, 0.0, 0.0]], [[nan, 1.0]], [[inf, 1.0]], [[0.0, 0.0]]],
)
def test_a_wrong_model_answer_is_refused(answer: list[list[float]]) -> None:
    class Wrong(FakeModel):
        def first_token_vectors(self, batch: Sequence[Tokens]) -> Sequence[Sequence[float]]:
            return answer

    with pytest.raises(UpstreamDataError):
        TextEncoder(SPEC, Wrong()).encode_passages(["a"])


def test_a_runtime_failure_never_carries_the_text() -> None:
    class Broken(FakeModel):
        def tokenize(self, texts: Sequence[str]) -> Sequence[Tokens]:
            raise RuntimeError(f"cannot read {texts}")

    with pytest.raises(UpstreamUnavailableError) as caught:
        TextEncoder(SPEC, Broken()).encode_passages(["secret text"])
    assert "secret" not in str(caught.value)
    assert caught.value.__suppress_context__


def write_model(directory: Path) -> None:
    (directory / "onnx").mkdir()
    (directory / "onnx" / "model.onnx").write_bytes(b"model")
    (directory / "tokenizer.json").write_bytes(b"tokenizer")


@pytest.mark.security
@pytest.mark.parametrize("name", [SPEC.model_file, SPEC.vocabulary_file])
def test_a_changed_or_missing_model_file_is_refused(tmp_path: Path, name: str) -> None:
    write_model(tmp_path)
    assert verified_files(tmp_path, SPEC) == {
        SPEC.model_file: b"model",
        SPEC.vocabulary_file: b"tokenizer",
    }
    (tmp_path / name).write_bytes(b"changed")
    with pytest.raises(UpstreamDataError):
        load_encoder(tmp_path, SPEC)
    (tmp_path / name).unlink()
    with pytest.raises(UpstreamUnavailableError):
        load_encoder(tmp_path, SPEC)


def test_a_model_that_cannot_be_loaded_is_unavailable(tmp_path: Path) -> None:
    write_model(tmp_path)  # the hashes match, but the bytes are not a model
    with pytest.raises(UpstreamUnavailableError):
        load_encoder(tmp_path, SPEC)


def test_every_part_of_the_recipe_changes_the_model_id() -> None:
    changes: list[dict[str, Any]] = [
        {"name": "test/other"},
        {"revision": "r2"},
        {"dimension": 3},
        {"max_tokens": 6},
        {"query_prefix": ""},
        {"model_sha256": sha("x")},
        {"vocabulary_sha256": sha("x")},
    ]
    ids = {SPEC.model_id, *(replace(SPEC, **change).model_id for change in changes)}
    assert len(ids) == len(changes) + 1
    assert SPEC.model_id.startswith("test/model@r1+")


def test_the_pinned_encoder_is_the_one_of_the_adr() -> None:
    adr = Path(__file__).resolve().parents[2] / "docs" / "adr" / "ADR-029.md"
    text = adr.read_text(encoding="utf-8")
    for value in (BGE_BASE_EN.name, BGE_BASE_EN.revision, BGE_BASE_EN.model_sha256):
        assert value in text
    assert (BGE_BASE_EN.dimension, BGE_BASE_EN.max_tokens) == (768, 512)
    assert (BGE_BASE_EN.pooling, BGE_BASE_EN.normalization) == ("cls", "l2")


def test_invalid_settings_are_refused(tmp_path: Path) -> None:
    changes: list[dict[str, Any]] = [
        {"name": ""},
        {"revision": ""},
        {"dimension": 0},
        {"max_tokens": 0},
        {"model_sha256": "latest"},
        {"vocabulary_sha256": "latest"},
    ]
    for change in changes:
        with pytest.raises(ValidationError):
            replace(SPEC, **change)
    with pytest.raises(ValidationError):
        TextEncoder(SPEC, FakeModel(), batch_size=0)
    with pytest.raises(ValidationError):
        load_encoder(tmp_path, SPEC, threads=0)
