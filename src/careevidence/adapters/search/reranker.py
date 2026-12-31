"""Local rerankers on PyTorch, one adapter for every candidate of ADR-005. None is the default.

It needs the optional dependency group ``search-gpu``, which is imported only when a model is
loaded. Nothing here downloads a file or runs code that comes with a model.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from importlib import import_module
from math import isfinite
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Any, Protocol

from careevidence.domain.errors import UpstreamDataError, UpstreamUnavailableError
from careevidence.domain.validation import require, require_sha256
from careevidence.retrieval.ports import RerankerTimeoutError
from careevidence.telemetry.logging import get_logger

WEIGHTS_FILE = "model.safetensors"
CONFIG_FILE = "config.json"
VOCABULARY_FILE = "tokenizer.json"
_UNKNOWN = frozenset({"<unk>", "[UNK]"})


class Precision(StrEnum):
    FLOAT32 = "float32"
    FLOAT16 = "float16"


class Device(StrEnum):
    CPU = "cpu"
    CUDA = "cuda"


@dataclass(frozen=True, slots=True)
class YesNoPrompt:
    """How a language model is asked for one word. Its text is never generated, only scored.

    ``body`` has the places ``{question}`` and ``{passage}``. Only the body is cut to fit.
    """

    prefix: str
    body: str
    suffix: str
    yes: str
    no: str


@dataclass(frozen=True, slots=True)
class RerankerSpec:
    """Everything that decides a score. All of it is part of ``model_id``.

    Without a prompt the model is a cross-encoder with one output. ``segments`` tells whether
    it was trained to receive which tokens are the question and which are the passage.
    """

    name: str
    revision: str
    max_tokens: int
    padding_id: int
    weights_sha256: str
    config_sha256: str
    vocabulary_sha256: str
    segments: bool = False
    prompt: YesNoPrompt | None = None
    precision: Precision = Precision.FLOAT32

    def __post_init__(self) -> None:
        require(bool(self.name and self.revision), "The model needs a name and a revision.")
        require(self.max_tokens >= 1, "The token limit must be positive.")
        require(self.padding_id >= 0, "The padding token must be a token ID.")
        for sha256 in (self.weights_sha256, self.config_sha256, self.vocabulary_sha256):
            require_sha256(sha256)

    @property
    def model_id(self) -> str:
        recipe = json.dumps(asdict(self), sort_keys=True).encode()
        return f"{self.name}@{self.revision}+{hashlib.sha256(recipe).hexdigest()[:12]}"


@dataclass(frozen=True, slots=True)
class PairTokens:
    """One question with one passage, and whether an end was cut to fit the model."""

    ids: tuple[int, ...]
    segments: tuple[int, ...]
    truncated: bool = False


class PairModel(Protocol):
    """The part that needs the model runtime. A higher score means more relevant."""

    def tokenize(self, question: str, passages: Sequence[str]) -> Sequence[PairTokens]: ...

    def scores(self, batch: Sequence[PairTokens]) -> Sequence[float]: ...


class LocalReranker:
    """Batches, order and time limit around a pair model. Safe to share by threads.

    One request uses the model at a time. The limit covers the wait for it and is checked before
    each batch, so a request can pass its limit by one batch at most.
    """

    def __init__(
        self,
        spec: RerankerSpec,
        model: PairModel,
        *,
        timeout_seconds: float,
        batch_size: int = 16,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        require(
            isfinite(timeout_seconds) and timeout_seconds > 0, "The time limit must be positive."
        )
        require(batch_size >= 1, "Batch size must be positive.")
        self._spec = spec
        self._model = model
        self._timeout = timeout_seconds
        self._batch_size = batch_size
        self._clock = clock
        self._turn = Lock()

    @property
    def model_id(self) -> str:
        return self._spec.model_id

    @property
    def timeout_seconds(self) -> float:
        return self._timeout

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        deadline = self._clock() + self._timeout
        if not self._turn.acquire(timeout=self._timeout):
            raise RerankerTimeoutError("The reranker is busy.")
        try:
            return self._score(query, passages, deadline)
        finally:
            self._turn.release()

    def _score(self, query: str, passages: Sequence[str], deadline: float) -> tuple[float, ...]:
        self._check_time(deadline)
        pairs = _run(lambda: self._model.tokenize(query, passages), len(passages))
        cut = sum(pair.truncated for pair in pairs)
        if cut:  # the model does not see the end of these passages
            get_logger(__name__).warning(
                "reranker_input_truncated",
                truncated=cut,
                total=len(pairs),
                max_tokens=self._spec.max_tokens,
                model_id=self.model_id,
            )
        by_length = sorted(range(len(pairs)), key=lambda place: len(pairs[place].ids))
        scores: dict[int, float] = {}
        for start in range(0, len(by_length), self._batch_size):
            self._check_time(deadline)
            places = by_length[start : start + self._batch_size]
            batch = [pairs[place] for place in places]
            scores.update(zip(places, self._batch_scores(batch), strict=True))
        return tuple(scores[place] for place in range(len(pairs)))

    def _batch_scores(self, batch: Sequence[PairTokens]) -> Sequence[float]:
        scores = _run(lambda: self._model.scores(batch), len(batch))
        if not all(isfinite(score) for score in scores):
            raise UpstreamDataError("The reranker gave a score that is not a number.")
        return scores

    def _check_time(self, deadline: float) -> None:
        if self._clock() >= deadline:
            raise RerankerTimeoutError("The reranker reached its time limit.")


def load_reranker(
    directory: Path,
    spec: RerankerSpec,
    *,
    device: Device,
    timeout_seconds: float,
    threads: int = 6,
    batch_size: int = 16,
) -> LocalReranker:
    """Load a model after its three files matched their pinned hashes.

    The weights are too large to keep twice in memory, so they are read again after the check.
    The directory must not be writable by others.
    """
    require(threads >= 1, "Thread count must be positive.")
    verify_files(directory, spec)
    model = _TorchModel(directory, spec, device, threads)
    return LocalReranker(spec, model, timeout_seconds=timeout_seconds, batch_size=batch_size)


def verify_files(directory: Path, spec: RerankerSpec) -> None:
    """Refuse a missing file or one that is not the pinned one."""
    pinned = {
        WEIGHTS_FILE: spec.weights_sha256,
        CONFIG_FILE: spec.config_sha256,
        VOCABULARY_FILE: spec.vocabulary_sha256,
    }
    for name, sha256 in pinned.items():
        try:
            with (directory / name).open("rb") as file:
                found = hashlib.file_digest(file, "sha256").hexdigest()
        except OSError as exc:
            raise UpstreamUnavailableError("A model file cannot be read.") from exc
        if found != sha256:
            raise UpstreamDataError("A model file does not match its pinned hash.")


class _TorchModel:
    """Tokenizer and PyTorch model on one device."""

    def __init__(self, directory: Path, spec: RerankerSpec, device: Device, threads: int) -> None:
        self._spec = spec
        self._device = device.value
        try:
            self._torch: Any = import_module("torch")
            self._load_tokenizer(directory)
            if device is Device.CPU:
                self._torch.set_num_threads(threads)
            self._model = self._load_model(directory).to(self._device).eval()
        except Exception as exc:
            raise UpstreamUnavailableError("The reranker cannot be loaded.") from exc

    def _load_tokenizer(self, directory: Path) -> None:
        tokenizers: Any = import_module("tokenizers")
        self._tokenizer = tokenizers.Tokenizer.from_str(
            (directory / VOCABULARY_FILE).read_text(encoding="utf-8")
        )
        self._tokenizer.no_padding()
        self._tokenizer.no_truncation()
        self._prefix: tuple[int, ...] = ()
        self._suffix: tuple[int, ...] = ()
        prompt = self._spec.prompt
        if prompt is not None:
            self._prefix = tuple(self._tokenizer.encode(prompt.prefix).ids)
            self._suffix = tuple(self._tokenizer.encode(prompt.suffix).ids)
            self._yes = self._tokenizer.token_to_id(prompt.yes)
            self._no = self._tokenizer.token_to_id(prompt.no)
            if self._yes is None or self._no is None:
                raise UpstreamDataError("The answer words are not single tokens.")
        # A separator or role marker written inside a document must not act as one, so
        # ``tokenize`` drops it. An unknown character is not a marker.
        self._markers = frozenset(
            number
            for number, token in self._tokenizer.get_added_tokens_decoder().items()
            if token.special and token.content not in _UNKNOWN
        )
        self._tokenizer.enable_truncation(
            self._spec.max_tokens - len(self._prefix) - len(self._suffix)
        )

    def _load_model(self, directory: Path) -> Any:
        transformers: Any = import_module("transformers")
        kind = "ForSequenceClassification" if self._spec.prompt is None else "ForCausalLM"
        model, report = getattr(transformers, f"AutoModel{kind}").from_pretrained(
            directory,
            dtype=getattr(self._torch, self._spec.precision.value),
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
            output_loading_info=True,
        )
        # The library fills a missing layer with random numbers and only logs a warning.
        if report["missing_keys"] or report["mismatched_keys"]:
            raise UpstreamDataError("The weights do not fill the model.")
        if self._spec.prompt is None and model.config.num_labels != 1:
            raise UpstreamDataError("The model does not give one score.")
        return model

    def tokenize(self, question: str, passages: Sequence[str]) -> Sequence[PairTokens]:
        prompt = self._spec.prompt
        texts = [
            (question, passage)
            if prompt is None
            else prompt.body.format(question=question, passage=passage)
            for passage in passages
        ]
        return [self._pair(encoding) for encoding in self._tokenizer.encode_batch(texts)]

    def _pair(self, encoding: Any) -> PairTokens:
        body = [
            (token, segment)
            for token, segment, added in zip(
                encoding.ids, encoding.type_ids, encoding.special_tokens_mask, strict=True
            )
            if added or token not in self._markers
        ]
        return PairTokens(
            ids=(*self._prefix, *(token for token, _ in body), *self._suffix),
            segments=(
                *(0,) * len(self._prefix),
                *(segment for _, segment in body),
                *(0,) * len(self._suffix),
            ),
            truncated=bool(encoding.overflowing),
        )

    def scores(self, batch: Sequence[PairTokens]) -> Sequence[float]:
        width = max(len(pair.ids) for pair in batch)
        feed = {
            "input_ids": self._grid([p.ids for p in batch], width, self._spec.padding_id),
            "attention_mask": self._grid([(1,) * len(p.ids) for p in batch], width, 0),
        }
        if self._spec.segments:
            feed["token_type_ids"] = self._grid([p.segments for p in batch], width, 0)
        with self._torch.inference_mode():
            if self._spec.prompt is None:
                raw = self._model(**feed).logits[:, 0].float()
            else:
                # Log odds of "yes". It orders like the probability, without rounding to 1.
                last = self._model(**feed, logits_to_keep=1, use_cache=False).logits[:, -1]
                raw = last[:, self._yes].float() - last[:, self._no].float()
            scores: list[float] = raw.cpu().tolist()
        return scores

    def _grid(self, rows: Sequence[Sequence[int]], width: int, fill: int) -> Any:
        """Pad on the right, or on the left when the last token is the one that answers."""
        padded = [
            [*row, *[fill] * (width - len(row))]
            if self._spec.prompt is None
            else [*[fill] * (width - len(row)), *row]
            for row in rows
        ]
        return self._torch.tensor(padded, dtype=self._torch.long, device=self._device)


def _run[T](call: Callable[[], Sequence[T]], expected: int) -> Sequence[T]:
    """One answer per input. A runtime error leaves without its text, which may quote the input."""
    try:
        answer = call()
    except Exception:
        raise UpstreamUnavailableError("The reranker failed.") from None
    if len(answer) != expected:
        raise UpstreamDataError("The reranker did not answer for every passage.")
    return answer
