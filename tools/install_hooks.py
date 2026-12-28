#!/usr/bin/env python3
"""Install the local Git hooks of this repository.

pre-commit manages the pre-commit and commit-msg hooks. The pre-push hook is ours,
because pre-commit only looks at the first reference of a push, and
'git push origin feature main' would reach main.

Linked worktrees share the hooks, so one run covers all of them. An existing
pre-push hook that this script did not write is never replaced.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "git-hooks" / "pre-push"
MARKER = "careevidence pre-push hook"


def install_pre_push(hooks: Path) -> Path:
    """Copy the pre-push hook, refusing to replace one from somewhere else."""
    target = hooks / "pre-push"
    if target.exists() and MARKER not in target.read_text(encoding="utf-8", errors="replace"):
        raise FileExistsError(f"{target} exists and was not installed by this script")
    hooks.mkdir(parents=True, exist_ok=True)
    target.write_bytes(SOURCE.read_bytes())
    target.chmod(0o755)
    return target


def main() -> int:
    hooks = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-path", "hooks"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    try:
        print(f"pre-push installed at {install_pre_push(Path(hooks))}")
    except FileExistsError as exc:
        print(f"hooks-install: {exc}", file=sys.stderr)
        return 1
    return subprocess.run([sys.executable, "-m", "pre_commit", "install"], check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
