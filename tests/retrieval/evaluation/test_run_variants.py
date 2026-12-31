"""What the command of T9 refuses before it reads a model or calls the engine."""

from __future__ import annotations

from pathlib import Path

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from tests.retrieval.evaluation import run_variants
from tests.retrieval.evaluation.run_variants import committed_code, main


@pytest.mark.parametrize("split", [DatasetSplit.CONFIRMATION, DatasetSplit.TEST])
def test_a_closed_split_is_refused(tmp_path: Path, split: DatasetSplit) -> None:
    with pytest.raises(ValidationError, match="Only train and selection"):
        main(tmp_path, tmp_path / "new.json", split)


def test_a_measurement_is_never_overwritten(tmp_path: Path) -> None:
    output = tmp_path / "old.json"
    output.write_text("{}", encoding="utf-8")
    with pytest.raises(ValidationError, match="never overwritten"):
        main(tmp_path, output, DatasetSplit.SELECTION)
    assert output.read_text(encoding="utf-8") == "{}"


def test_code_that_is_not_committed_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = {"status": "", "rev-parse": "a" * 40}
    monkeypatch.setattr(run_variants, "_git", lambda *arguments: answers[arguments[0]])
    assert committed_code() == "a" * 40
    answers["status"] = " M src/changed.py"
    with pytest.raises(ValidationError, match="Commit the changes"):
        committed_code()
