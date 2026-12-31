"""What the command of T9 refuses before it reads a model or calls the engine."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from careevidence.adapters.search.reranker import Device
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.retrieval.manifest import load_manifest
from tests.retrieval.evaluation.run_variants import (
    BASELINE,
    ROOT,
    RerankerRun,
    chosen_rerankers,
    committed_code,
    main,
    reranked,
)


@pytest.mark.parametrize("split", [DatasetSplit.CONFIRMATION, DatasetSplit.TEST])
def test_a_closed_split_is_refused(tmp_path: Path, split: DatasetSplit) -> None:
    with pytest.raises(ValidationError, match="Only train and selection"):
        main([str(tmp_path), str(tmp_path / "new.json"), "--split", split.value])


def test_a_measurement_is_never_overwritten(tmp_path: Path) -> None:
    output = tmp_path / "old.json"
    output.write_text("{}", encoding="utf-8")
    with pytest.raises(ValidationError, match="never overwritten"):
        main([str(tmp_path), str(output)])
    assert output.read_text(encoding="utf-8") == "{}"


def test_code_that_is_not_committed_is_refused() -> None:
    clean = f"# branch.oid {'a' * 40}\n# branch.head feat/x\n"
    assert committed_code(clean) == "a" * 40
    for changed in ("1 .M N... 100644 100644 100644 a b src/changed.py\n", "? new.py\n"):
        with pytest.raises(ValidationError, match="Commit the changes"):
            committed_code(clean + changed)
    with pytest.raises(ValidationError, match="output of git status"):
        committed_code("")


class Model:
    model_id = "fake@1"
    timeout_seconds = 0.5

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        raise NotImplementedError


def test_a_reranked_variant_changes_only_the_model_and_the_depth() -> None:
    base = load_manifest(ROOT / "config" / "retrieval" / f"{BASELINE}.json")
    found = reranked(base, RerankerRun("r3-fake", 20, Model), Model())
    before, after = base.model_dump(), found.model_dump()
    assert {name for name in before if before[name] != after[name]} == {
        "name",
        "pool_limit",
        "reranker",
    }
    assert found.reranker is not None
    assert (found.pool_limit, found.reranker.model_id) == (20, "fake@1")
    assert found.reranker.timeout_seconds == 0.5
    assert found.sha256() != base.sha256()
    for depth in (0, base.pool_limit + 1):
        with pytest.raises(ValidationError, match="depth must fit"):
            reranked(base, RerankerRun("r3-fake", depth, Model), Model())


def test_only_pinned_candidates_with_a_depth_are_accepted(tmp_path: Path) -> None:
    name = "cross-encoder/ms-marco-MiniLM-L6-v2"
    (run,) = chosen_rerankers(tmp_path, [f"{name}=20"], Device.CPU, 1.0)
    assert (run.name, run.depth) == ("r3-ms-marco-minilm-l6-v2-20-cpu", 20)
    for wrong in (name, f"{name}=x", "other/model=20"):
        with pytest.raises(ValidationError, match="pinned candidate"):
            chosen_rerankers(tmp_path, [wrong], Device.CPU, 1.0)
