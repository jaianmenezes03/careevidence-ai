"""The local reranker around a fake model. ``reranker_check`` covers the real runtime."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Any

import pytest
from structlog.testing import capture_logs

from careevidence.adapters.search import reranker as adapter
from careevidence.adapters.search.reranker import (
    Device,
    LocalReranker,
    PairTokens,
    Precision,
    RerankerSpec,
    YesNoPrompt,
    load_reranker,
    verify_files,
)
from careevidence.adapters.search.reranker_candidates import CANDIDATES
from careevidence.domain.errors import (
    UpstreamDataError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.retrieval.ports import RerankerPort, RerankerTimeoutError
from careevidence.retrieval.rerank import DegradationReason, rerank
from tests.retrieval.test_rerank import pool_of

FILES = {
    "model.safetensors": b"weights",
    "config.json": b"config",
    "tokenizer.json": b"vocabulary",
}
WEIGHTS, CONFIG, VOCABULARY = (hashlib.sha256(content).hexdigest() for content in FILES.values())
PROMPT = YesNoPrompt("p", "{question} {passage}", "s", "yes", "no")
SPEC = RerankerSpec(
    name="test/model",
    revision="r1",
    max_tokens=8,
    padding_id=0,
    weights_sha256=WEIGHTS,
    config_sha256=CONFIG,
    vocabulary_sha256=VOCABULARY,
)


class FakeModel:
    """One token per character. The score is the code of the first letter of the passage."""

    def __init__(self, answer: Callable[[Sequence[PairTokens]], Any] | None = None) -> None:
        self.questions: list[str] = []
        self.batches: list[list[int]] = []
        self._answer = answer

    def tokenize(self, question: str, passages: Sequence[str]) -> Sequence[PairTokens]:
        self.questions.append(question)
        limit = SPEC.max_tokens
        return [PairTokens(tuple(map(ord, p[:limit])), (), len(p) > limit) for p in passages]

    def scores(self, batch: Sequence[PairTokens]) -> Any:
        self.batches.append([len(pair.ids) for pair in batch])
        return self._answer(batch) if self._answer else [float(pair.ids[0]) for pair in batch]


def ranker(model: FakeModel, **options: Any) -> LocalReranker:
    return LocalReranker(SPEC, model, **{"timeout_seconds": 5.0} | options)


def test_batches_go_by_length_and_scores_keep_the_given_order() -> None:
    model = FakeModel()
    port: RerankerPort = ranker(model, batch_size=2)
    assert port.score("why?", ["cccc", "a", "bbb", "dd", "eeeee"]) == tuple(map(float, b"cabde"))
    assert model.batches == [[1, 2], [3, 4], [5]]
    assert model.questions == ["why?"]
    assert (port.model_id, port.timeout_seconds) == (SPEC.model_id, 5.0)


def test_no_passage_gives_no_score() -> None:
    model = FakeModel()
    assert ranker(model).score("why?", []) == ()
    assert model.batches == []


def test_a_cut_passage_is_reported_without_its_content() -> None:
    with capture_logs() as logs:
        ranker(FakeModel()).score("secret question", ["short", "secret passage"])
        ranker(FakeModel()).score("secret question", ["short"])
    assert logs == [
        {
            "event": "reranker_input_truncated",
            "log_level": "warning",
            "truncated": 1,
            "total": 2,
            "max_tokens": 8,
            "model_id": SPEC.model_id,
        }
    ]


@pytest.mark.parametrize("answer", [[], [1.0], [1.0] * 3, [1.0, float("nan")], [float("inf")] * 2])
def test_a_wrong_model_answer_is_refused(answer: list[float]) -> None:
    with pytest.raises(UpstreamDataError):
        ranker(FakeModel(lambda _: answer)).score("why?", ["a", "b"])


def test_a_missing_tokenized_passage_is_refused() -> None:
    class Short(FakeModel):
        def tokenize(self, question: str, passages: Sequence[str]) -> Sequence[PairTokens]:
            return super().tokenize(question, passages[1:])

    with pytest.raises(UpstreamDataError):
        ranker(Short()).score("why?", ["a", "b"])


@pytest.mark.security
def test_a_runtime_failure_never_carries_the_text_and_frees_the_model() -> None:
    def broken(batch: Sequence[PairTokens]) -> object:
        raise RuntimeError("cannot read secret passage")

    model = FakeModel(broken)
    reranker = ranker(model, timeout_seconds=0.2)
    for _ in range(2):  # a kept lock would turn the second failure into a timeout
        with pytest.raises(UpstreamUnavailableError) as caught:
            reranker.score("secret question", ["a"])
        assert not isinstance(caught.value, RerankerTimeoutError)
        assert "secret" not in str(caught.value)
        assert caught.value.__suppress_context__


def test_the_time_limit_stops_before_the_next_batch() -> None:
    now = [100.0]

    def slow(batch: Sequence[PairTokens]) -> list[float]:
        now[0] += 2.0
        return [1.0] * len(batch)

    model = FakeModel(slow)
    limited = ranker(model, batch_size=1, clock=lambda: now[0])
    with pytest.raises(RerankerTimeoutError):
        limited.score("why?", list("abcdef"))
    assert len(model.batches) == 3  # they start at 0, 2 and 4 seconds of 5


def test_time_spent_waiting_counts_and_stops_before_any_work() -> None:
    times = iter([0.0, 5.0])
    model = FakeModel()
    with pytest.raises(RerankerTimeoutError):
        ranker(model, clock=lambda: next(times)).score("why?", ["a"])
    assert model.questions == []


def test_only_one_request_uses_the_model_and_the_others_do_not_wait_forever() -> None:
    inside, leave = Event(), Event()

    def hold(batch: Sequence[PairTokens]) -> list[float]:
        inside.set()
        assert leave.wait(10)
        return [1.0] * len(batch)

    model = FakeModel(hold)
    shared = ranker(model, timeout_seconds=0.2)
    with ThreadPoolExecutor(1) as other:
        first = other.submit(shared.score, "first", ["a"])
        try:
            assert inside.wait(10)
            with pytest.raises(RerankerTimeoutError):
                shared.score("second", ["a"])
        finally:
            leave.set()
        assert first.result(10) == (1.0,)
    assert model.questions == ["first"]


def test_a_time_limit_becomes_a_visible_degradation() -> None:
    times = iter([0.0, 9.0])
    result = rerank("why?", pool_of("a", "b"), ranker(FakeModel(), clock=lambda: next(times)))
    assert result.degradation is not None
    assert result.degradation.reason is DegradationReason.TIMEOUT


def write_model(directory: Path) -> None:
    for name, content in FILES.items():
        (directory / name).write_bytes(content)


@pytest.mark.security
@pytest.mark.parametrize("name", FILES)
def test_a_changed_or_missing_model_file_is_refused(tmp_path: Path, name: str) -> None:
    write_model(tmp_path)
    verify_files(tmp_path, SPEC)
    (tmp_path / name).write_bytes(b"changed")
    with pytest.raises(UpstreamDataError):
        load_reranker(tmp_path, SPEC, device=Device.CPU, timeout_seconds=1)
    (tmp_path / name).unlink()
    with pytest.raises(UpstreamUnavailableError):
        load_reranker(tmp_path, SPEC, device=Device.CPU, timeout_seconds=1)


def test_a_model_that_cannot_be_loaded_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(name: str) -> object:
        raise ModuleNotFoundError(name)

    write_model(tmp_path)
    monkeypatch.setattr(adapter, "import_module", missing)
    with pytest.raises(UpstreamUnavailableError):
        load_reranker(tmp_path, SPEC, device=Device.CPU, timeout_seconds=1)


def test_every_part_of_the_recipe_changes_the_model_id() -> None:
    changes: list[dict[str, Any]] = [
        {"name": "test/other"},
        {"revision": "r2"},
        {"max_tokens": 9},
        {"padding_id": 1},
        {"weights_sha256": CONFIG},
        {"config_sha256": WEIGHTS},
        {"vocabulary_sha256": WEIGHTS},
        {"segments": True},
        {"precision": Precision.FLOAT16},
        {"prompt": PROMPT},
        {"prompt": replace(PROMPT, body="{passage} {question}")},
    ]
    ids = {SPEC.model_id, *(replace(SPEC, **change).model_id for change in changes)}
    assert len(ids) == len(changes) + 1
    assert SPEC.model_id.startswith("test/model@r1+")


def test_the_candidates_are_the_ones_of_the_approved_plan() -> None:
    plan = Path(__file__).resolve().parents[2] / "docs" / "plans" / "H3-T9-plan.md"
    rows = re.findall(r"^\| `(.+?)` \| `(.+?)` \|", plan.read_text(encoding="utf-8"), re.M)
    late_interaction = "lightonai/GTE-ModernColBERT-v1"  # T9-C, with stored document vectors
    pinned = {name: revision for name, revision in rows if name != late_interaction}
    assert {spec.name: spec.revision[:12] for spec in CANDIDATES} == pinned
    assert {spec.max_tokens for spec in CANDIDATES} == {512}


def test_invalid_settings_are_refused(tmp_path: Path) -> None:
    changes: list[dict[str, Any]] = [
        {"name": ""},
        {"revision": ""},
        {"max_tokens": 0},
        {"padding_id": -1},
        {"weights_sha256": "latest"},
        {"config_sha256": "latest"},
        {"vocabulary_sha256": "latest"},
    ]
    for change in changes:
        with pytest.raises(ValidationError):
            replace(SPEC, **change)
    options: list[dict[str, Any]] = [{"batch_size": 0}]
    options += [{"timeout_seconds": seconds} for seconds in (0, -1, float("inf"), float("nan"))]
    for option in options:
        with pytest.raises(ValidationError):
            ranker(FakeModel(), **option)
    with pytest.raises(ValidationError):
        load_reranker(tmp_path, SPEC, device=Device.CPU, timeout_seconds=1, threads=0)
