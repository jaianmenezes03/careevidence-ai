"""The SessionStart hook gives a new session what it needs to continue."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "session-context.sh"
PLAN = """# Plan

- [ ] T9 outside the order

### T1. First
First text.

### T10. Tenth
Tenth text.

### T2. Second
Second text.

## Order

- [x] T1
- [ ] T10
- [ ] T2
"""


def _run(repo: Path) -> str:
    shell = shutil.which("sh")
    assert shell is not None, "Git for Windows and Linux both provide sh"
    result = subprocess.run(  # noqa: S603 - fixed script in a temporary repository
        [shell, SCRIPT.as_posix()], cwd=repo, capture_output=True, encoding="utf-8", check=False
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git = shutil.which("git")
    assert git is not None
    subprocess.run([git, "init", "-q", "-b", "feat/x", str(tmp_path)], check=True)  # noqa: S603
    (tmp_path / "docs" / "plans").mkdir(parents=True)
    (tmp_path / "docs" / "STATE.md").write_text(
        "- **Active Phase:** H2, following `docs/plans/H2-plan.md`\nbackend state\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "plans" / "H2-plan.md").write_text(PLAN, encoding="utf-8")
    return tmp_path


def test_first_open_task_of_the_order_is_shown_with_its_text(repo: Path) -> None:
    output = _run(repo)
    assert output.startswith("## No commits yet on feat/x")
    assert "Tenth text." in output
    assert "First text." not in output
    assert "Second text." not in output
    assert "backend state" in output


def test_frontend_state_is_shown_only_when_it_exists(repo: Path) -> None:
    assert "docs/frontend/STATE.md" not in _run(repo)
    (repo / "docs" / "frontend").mkdir()
    (repo / "docs" / "frontend" / "STATE.md").write_text("frontend state\n", encoding="utf-8")
    assert "frontend state" in _run(repo)


def test_missing_state_or_finished_plan_does_not_fail(repo: Path) -> None:
    plan = repo / "docs" / "plans" / "H2-plan.md"
    plan.write_text(PLAN.replace("[ ]", "[x]"), encoding="utf-8")
    assert "No open task" in _run(repo)
    (repo / "docs" / "STATE.md").unlink()
    assert "no active plan" in _run(repo)


def test_every_kind_of_session_start_runs_the_same_script() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    (entry,) = settings["hooks"]["SessionStart"]
    assert set(entry["matcher"].split("|")) == {"startup", "clear", "resume", "compact"}
    assert [hook["command"] for hook in entry["hooks"]] == ["sh scripts/session-context.sh"]


def test_the_active_plan_of_this_repository_is_readable() -> None:
    task = _run(ROOT).split("--- next task (docs/plans/", 1)[1].split("--- docs/STATE.md", 1)[0]
    assert "- **Proof:**" in task or "No open task" in task
