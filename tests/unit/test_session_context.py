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


def _git(repo: Path, *args: str) -> None:
    git = shutil.which("git")
    assert git is not None
    identity = ["-c", "user.name=ci", "-c", "user.email=ci@example.invalid"]
    subprocess.run([git, *identity, *args], cwd=repo, check=True)  # noqa: S603


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "feat/x")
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


LANE_STATES = {
    "backend": "docs/STATE.md",
    "frontend": "docs/frontend/STATE.md",
    "h3": "docs/plans/H3-STATE.md",
    "h45": "docs/plans/H45-STATE.md",
    "h6": "docs/plans/H6-STATE.md",
}


def _add_lanes(repo: Path) -> None:
    (repo / "docs" / "frontend").mkdir()
    for lane, state in LANE_STATES.items():
        if lane != "backend":
            plan = f"docs/plans/{lane}-plan.md"
            (repo / state).write_text(f"- **Plan:** `{plan}`\n{lane} state\n", encoding="utf-8")
            (repo / plan).write_text(f"# {lane}\n", encoding="utf-8")


def _assert_only_lane(output: str, lane: str) -> None:
    assert f"--- lane: {lane} ---" in output
    assert {name for name in LANE_STATES if f"\n{name} state\n" in output} == {lane}


@pytest.mark.parametrize(
    ("branch", "lane"),
    [
        ("feat/h2-workflow", "backend"),
        ("chore/anything", "backend"),
        ("docs/evalops-h6-addendum", "backend"),
        ("feat/fe-shell", "frontend"),
        ("ci/frontend-always-report", "frontend"),
        ("feat/h3-retrieval-contracts", "h3"),
        ("feat/h4-graph-model", "h45"),
        ("feat/h5-agents", "h45"),
        ("lane/h45-agents", "h45"),
        ("docs/h6-evaluation-inventory", "h6"),
    ],
)
def test_branch_selects_the_state_and_plan_of_its_lane(repo: Path, branch: str, lane: str) -> None:
    _add_lanes(repo)
    _git(repo, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
    output = _run(repo)
    _assert_only_lane(output, lane)
    plan = "H2-plan.md" if lane == "backend" else f"{lane}-plan.md"
    assert f"--- next task (docs/plans/{plan}) ---" in output


@pytest.mark.parametrize(
    ("folder", "branch", "lane"),
    [
        ("h2-backend", "chore/x", "backend"),
        ("frontend", "chore/x", "frontend"),
        ("h3-retrieval", "chore/x", "h3"),
        ("h45-agents", "chore/x", "h45"),
        ("h6-evalops", "chore/x", "h6"),
        ("h6-evalops", "feat/h3-x", "h3"),
        ("frontend", "feat/h2-x", "backend"),
    ],
)
def test_worktree_folder_decides_when_the_branch_names_no_lane(
    repo: Path, folder: str, branch: str, lane: str
) -> None:
    _add_lanes(repo)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "chore: baseline")
    worktree = repo / "trees" / folder
    _git(repo, "worktree", "add", "-q", "-b", branch, str(worktree))
    _assert_only_lane(_run(worktree), lane)


def test_lane_plan_is_used_when_its_state_names_none(repo: Path) -> None:
    _add_lanes(repo)
    (repo / "docs/plans/H45-STATE.md").write_text("h45 state\n", encoding="utf-8")
    (repo / "docs/plans/H4-plan.md").write_text(PLAN, encoding="utf-8")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/feat/h4-x")
    output = _run(repo)
    assert "--- next task (docs/plans/H4-plan.md) ---" in output
    assert "Tenth text." in output


def test_open_task_can_come_from_the_list_in_the_state_file(repo: Path) -> None:
    _add_lanes(repo)
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/docs/h6-x")
    assert "No task list with boxes" in _run(repo)
    state = repo / LANE_STATES["h6"]
    state.write_text(
        "`docs/plans/h6-plan.md`\n\n## Tasks\n\n- [x] T1 one\n- [ ] T2 two\n", encoding="utf-8"
    )
    (repo / "docs/plans/h6-plan.md").write_text(PLAN.split("## Order")[0], encoding="utf-8")
    output = _run(repo)
    assert "Second text." in output
    assert "First text." not in output


def test_missing_state_or_finished_plan_does_not_fail(repo: Path) -> None:
    plan = repo / "docs" / "plans" / "H2-plan.md"
    plan.write_text(PLAN.replace("[ ]", "[x]"), encoding="utf-8")
    assert "No open task" in _run(repo)
    (repo / "docs" / "STATE.md").unlink()
    assert "no active plan" in _run(repo)
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/feat/h3-x")
    assert "no active plan in docs/plans/H3-STATE.md" in _run(repo)


def test_every_kind_of_session_start_runs_the_same_script() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    (entry,) = settings["hooks"]["SessionStart"]
    assert set(entry["matcher"].split("|")) == {"startup", "clear", "resume", "compact"}
    assert [hook["command"] for hook in entry["hooks"]] == ["sh scripts/session-context.sh"]


def test_the_active_plan_of_this_repository_is_readable() -> None:
    task = _run(ROOT).split("--- next task (docs/plans/", 1)[1].split("\n--- docs/", 1)[0]
    assert "- **Proof:**" in task or "No open task" in task or "No task list" in task
