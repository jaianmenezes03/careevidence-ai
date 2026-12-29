"""The pinned text encoder on ONNX Runtime (ADR-029).

It needs the optional dependency group ``search``, which is imported only when a model is
loaded. Nothing here downloads a file.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from importlib import import_module
from math import fsum, isfinite, sqrt
from pathlib import Path
from typing import Any, Protocol

from careevidence.domain.errors import UpstreamDataError, UpstreamUnavailableError
from careevidence.domain.validation import require, require_sha256
from careevidence.telemetry.logging import get_logger


@dataclass(frozen=True, slots=True)
class EncoderSpec:
    """Everything that decides the value of a vector. All of it is part of ``model_id``.

    The vector is the first token of the last layer (CLS), scaled to length 1.
    """

    name: str
    revision: str
    dimension: int
    max_tokens: int
    query_prefix: str
    model_file: str
    model_sha256: str
    vocabulary_file: str
    vocabulary_sha256: str
    pooling: str = field(default="cls", init=False)
    normalization: str = field(default="l2", init=False)

    def __post_init__(self) -> None:
        require(bool(self.name and self.revision), "The model needs a name and a revision.")
        require(self.dimension >= 1 and self.max_tokens >= 1, "Model sizes must be positive.")
        require_sha256(self.model_sha256)
        require_sha256(self.vocabulary_sha256)

    @property
    def model_id(self) -> str:
        recipe = json.dumps(asdict(self), sort_keys=True).encode()
        return f"{self.name}@{self.revision}+{hashlib.sha256(recipe).hexdigest()[:12]}"


BGE_BASE_EN = EncoderSpec(
    name="BAAI/bge-base-en-v1.5",
    revision="a5beb1e3e68b9ab74eb54cfd186867f64f240e1a",
    dimension=768,
    max_tokens=512,
    query_prefix="Represent this sentence for searching relevant passages: ",
    model_file="onnx/model.onnx",
    model_sha256="9bc579acdba21c253c62a9bf866891355a63ffa3442b52c8a37d75b2ccb91848",
    vocabulary_file="tokenizer.json",
    vocabulary_sha256="d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
)


@dataclass(frozen=True, slots=True)
class Tokens:
    """Token IDs of one text, and whether its end was cut to fit the model."""

    ids: tuple[int, ...]
    truncated: bool = False


class TokenModel(Protocol):
    """The part that needs the model runtime."""

    def tokenize(self, texts: Sequence[str]) -> Sequence[Tokens]: ...

    def first_token_vectors(self, batch: Sequence[Tokens]) -> Sequence[Sequence[float]]: ...


class TextEncoder:
    """Prefix, batches, order and normalization around a token model. Safe to share by threads."""

    def __init__(self, spec: EncoderSpec, model: TokenModel, *, batch_size: int = 16) -> None:
        require(batch_size >= 1, "Batch size must be positive.")
        self._spec = spec
        self._model = model
        self._batch_size = batch_size

    @property
    def model_id(self) -> str:
        return self._spec.model_id

    @property
    def dimension(self) -> int:
        return self._spec.dimension

    def encode_query(self, text: str) -> tuple[float, ...]:
        return self._encode([self._spec.query_prefix + text], "query")[0]

    def encode_passages(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        return self._encode(texts, "passage")

    def _encode(self, texts: Sequence[str], kind: str) -> tuple[tuple[float, ...], ...]:
        tokens = _run(self._model.tokenize, texts)
        cut = sum(t.truncated for t in tokens)
        if cut:  # the end of these texts is invisible to vector search
            get_logger(__name__).warning(
                "encoder_input_truncated",
                kind=kind,
                truncated=cut,
                total=len(texts),
                max_tokens=self._spec.max_tokens,
                model_id=self.model_id,
            )
        by_length = sorted(range(len(texts)), key=lambda i: len(tokens[i].ids))
        vectors: dict[int, tuple[float, ...]] = {}
        for start in range(0, len(by_length), self._batch_size):
            places = by_length[start : start + self._batch_size]
            batch = [tokens[i] for i in places]
            raw = _run(self._model.first_token_vectors, batch)
            for place, vector in zip(places, raw, strict=True):
                vectors[place] = self._unit(vector)
        return tuple(vectors[i] for i in range(len(texts)))

    def _unit(self, vector: Sequence[float]) -> tuple[float, ...]:
        length = sqrt(fsum(v * v for v in vector))
        if len(vector) != self.dimension or not isfinite(length) or length == 0:
            raise UpstreamDataError
        return tuple(v / length for v in vector)


def load_encoder(
    directory: Path, spec: EncoderSpec = BGE_BASE_EN, *, threads: int = 6, batch_size: int = 16
) -> TextEncoder:
    """Load the model from the exact bytes that matched the pinned hashes."""
    require(threads >= 1, "Thread count must be positive.")
    files = verified_files(directory, spec)
    return TextEncoder(spec, _OnnxModel(spec, files, threads), batch_size=batch_size)


def verified_files(directory: Path, spec: EncoderSpec) -> Mapping[str, bytes]:
    """Read both files and refuse any that is not the pinned one."""
    pinned = {spec.model_file: spec.model_sha256, spec.vocabulary_file: spec.vocabulary_sha256}
    contents: dict[str, bytes] = {}
    for name, sha256 in pinned.items():
        try:
            contents[name] = (directory / name).read_bytes()
        except OSError as exc:
            raise UpstreamUnavailableError("A model file cannot be read.") from exc
        if hashlib.sha256(contents[name]).hexdigest() != sha256:
            raise UpstreamDataError("A model file does not match its pinned hash.")
    return contents


class _OnnxModel:
    """Tokenizer and ONNX session on the CPU."""

    def __init__(self, spec: EncoderSpec, files: Mapping[str, bytes], threads: int) -> None:
        try:
            self._numpy: Any = import_module("numpy")
            runtime: Any = import_module("onnxruntime")
            tokenizers: Any = import_module("tokenizers")
            self._tokenizer = tokenizers.Tokenizer.from_str(files[spec.vocabulary_file].decode())
            self._tokenizer.no_padding()
            self._tokenizer.enable_truncation(spec.max_tokens)
            options = runtime.SessionOptions()
            options.intra_op_num_threads = threads
            self._session = runtime.InferenceSession(
                files[spec.model_file], options, providers=["CPUExecutionProvider"]
            )
        except Exception as exc:
            raise UpstreamUnavailableError("The encoder cannot be loaded.") from exc

    def tokenize(self, texts: Sequence[str]) -> Sequence[Tokens]:
        encodings = self._tokenizer.encode_batch(list(texts))
        return [Tokens(tuple(e.ids), bool(e.overflowing)) for e in encodings]

    def first_token_vectors(self, batch: Sequence[Tokens]) -> Sequence[Sequence[float]]:
        width = max(len(t.ids) for t in batch)
        ids = self._numpy.zeros((len(batch), width), self._numpy.int64)
        mask = self._numpy.zeros_like(ids)
        for row, tokens in enumerate(batch):
            ids[row, : len(tokens.ids)] = tokens.ids
            mask[row, : len(tokens.ids)] = 1
        feed = {
            "input_ids": ids,
            "attention_mask": mask,
            "token_type_ids": self._numpy.zeros_like(ids),
        }
        vectors: Sequence[Sequence[float]] = self._session.run(["last_hidden_state"], feed)[0][
            :, 0
        ].tolist()
        return vectors


def _run[A, T](call: Callable[[Sequence[A]], Sequence[T]], inputs: Sequence[A]) -> Sequence[T]:
    """One answer per input. A runtime error leaves without its text, which may quote the input."""
    try:
        answer = call(inputs)
    except Exception:
        raise UpstreamUnavailableError("The encoder failed.") from None
    if len(answer) != len(inputs):
        raise UpstreamDataError
    return answer
