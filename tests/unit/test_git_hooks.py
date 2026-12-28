"""The local Git hooks refuse what the pull request checks would refuse later."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit

TOOLS = Path(__file__).resolve().parents[2] / "tools"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    identity = ["-c", "user.name=ci", "-c", "user.email=ci@example.invalid"]
    command = ["git", *identity, *args]
    return subprocess.run(  # noqa: S603 - fixed command in a temporary repository
        command, cwd=repo, capture_output=True, text=True, check=False
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A clone whose remote already has main, with the pre-push hook installed."""
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    _git(tmp_path, "init", "-q", "-b", "main", str(work))
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "commit", "-q", "--allow-empty", "-m", "chore: baseline")
    assert _git(work, "push", "-q", "origin", "main").returncode == 0
    _load("install_hooks").install_pre_push(work / ".git" / "hooks")
    _git(work, "switch", "-q", "-c", "feat/x")
    _git(work, "commit", "-q", "--allow-empty", "-m", "feat: change")
    return work


def test_branch_push_is_allowed(repo: Path) -> None:
    result = _git(repo, "push", "origin", "feat/x")
    assert result.returncode == 0, result.stderr
    assert _git(repo, "push", "origin", "feat/x:refs/heads/release/main").returncode == 0


@pytest.mark.parametrize(
    "refspecs",
    [["HEAD:main"], ["feat/x", "feat/x:main"], ["feat/x:refs/heads/main"], [":main"]],
    ids=["head", "second reference", "full name", "delete"],
)
def test_push_that_reaches_main_is_refused(repo: Path, refspecs: list[str]) -> None:
    before = _git(repo, "ls-remote", "origin").stdout
    result = _git(repo, "push", "origin", *refspecs)
    assert result.returncode != 0
    assert "pull request" in result.stderr
    assert _git(repo, "ls-remote", "origin").stdout == before


def test_installer_updates_its_own_hook_and_keeps_a_foreign_one(tmp_path: Path) -> None:
    install = _load("install_hooks").install_pre_push
    target = install(tmp_path / "hooks")
    target.write_text("# careevidence pre-push hook\nold", encoding="utf-8")
    assert install(tmp_path / "hooks").read_bytes() == (TOOLS / "git-hooks/pre-push").read_bytes()
    target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        install(tmp_path / "hooks")
    assert target.read_text(encoding="utf-8") == "#!/bin/sh\nexit 0\n"


def _check(repo: Path, message: str) -> int:
    path = repo / "MSG"
    path.write_text(message, encoding="utf-8")
    command = [sys.executable, str(TOOLS / "check_commit_message.py"), "--message-file", str(path)]
    result = subprocess.run(  # noqa: S603 - fixed interpreter and repo script path
        command, cwd=repo, capture_output=True, check=False
    )
    return result.returncode


def test_commit_message_file(repo: Path) -> None:
    assert _check(repo, "# a comment\nfeat: add hooks\n\nBody of the change.\n# On branch x\n") == 0
    assert _check(repo, "add hooks\n") == 1
    assert _check(repo, "# only comments\n") == 1
    assert _check(repo, "Merge branch 'main'\n") == 1


def test_merge_commit_is_not_checked(repo: Path) -> None:
    _git(repo, "switch", "-q", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "fix: other")
    assert _git(repo, "merge", "--no-commit", "--no-ff", "feat/x").returncode == 0
    assert _check(repo, "Merge branch 'feat/x'\n") == 0
