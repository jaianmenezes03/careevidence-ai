#!/usr/bin/env python3
"""Block gate tampering and test weakening in a pull request diff.

Pure standard-library checker executed from the trusted base branch by the
pull-request policy workflow. It inspects a git diff and the pull request labels
and fails (exit 1) unless the 'gate-change' label is present when the diff:

* touches a protected harness/gate path:
  .github/workflows/, tools/, pyproject.toml, AGENTS.md,
  CLAUDE.md, .claude/settings.json, .pre-commit-config.yaml;
* adds a test-weakening pattern inside test files (tests/ or test_*.py /
  *_test.py): @pytest.mark.skip, pytest.skip(, # type: ignore,
  # noqa, pragma: no cover;
* deletes a test function (a removed line defining 'def test_' or
  'async def test_') inside test files.

Diff sources (exactly one):

* --base REF --head REF   diff from the merge base of the two refs to --head
                          (falls back to a direct comparison when no merge
                          base exists);
* --diff-file PATH        a unified diff previously produced by 'git diff'.

--labels is a comma-separated list of pull request label names.

Exit codes: 0 when the diff is acceptable, 1 on violation or error.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

GATE_LABEL = "gate-change"

PROTECTED_PREFIXES: tuple[str, ...] = (".github/workflows/", "tools/")
PROTECTED_FILES: frozenset[str] = frozenset(
    {
        "pyproject.toml",
        "AGENTS.md",
        "CLAUDE.md",
        ".claude/settings.json",
        ".pre-commit-config.yaml",
    }
)

WEAKENING_PATTERNS: tuple[str, ...] = (
    "@pytest.mark.skip",
    "pytest.skip(",
    "# type: ignore",
    "# noqa",
    "pragma: no cover",
)

TEST_DEF_PATTERN = re.compile(r"^\s*(?:async\s+)?def\s+test_")
GIT_HEADER_PATHS = re.compile(r'^diff --git (?:"?a/(?P<old>.*?)"?) (?:"?b/(?P<new>.*?)"?)$')


@dataclass
class FileChange:
    """One file entry of a unified diff."""

    old_path: str | None = None
    new_path: str | None = None
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    @property
    def paths(self) -> list[str]:
        ordered: list[str] = []
        for path in (self.old_path, self.new_path):
            if path is not None and path not in ordered:
                ordered.append(path)
        return ordered

    @property
    def display_path(self) -> str:
        return self.new_path or self.old_path or "<unknown>"


@dataclass(frozen=True)
class Violation:
    path: str
    reason: str


def _unquote(path: str) -> str:
    if len(path) >= 2 and path.startswith('"') and path.endswith('"'):
        inner = path[1:-1]
        try:
            return inner.encode("latin-1").decode("unicode_escape")
        except UnicodeDecodeError:
            return inner
    return path


def normalize_path(raw: str) -> str | None:
    """Normalize a diff path; return None for /dev/null."""
    path = _unquote(raw.strip().split("\t", 1)[0])
    if path == "/dev/null":
        return None
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path.replace("\\", "/")


def is_protected(path: str) -> bool:
    return path in PROTECTED_FILES or path.startswith(PROTECTED_PREFIXES)


def is_test_file(path: str) -> bool:
    pure = PurePosixPath(path)
    if pure.suffix != ".py":
        return False
    return (
        path.startswith("tests/") or pure.name.startswith("test_") or pure.name.endswith("_test.py")
    )


def parse_diff(diff_text: str) -> list[FileChange]:
    """Parse a unified git diff into per-file changes."""
    changes: list[FileChange] = []
    current: FileChange | None = None
    in_hunk = False

    for raw_line in diff_text.split("\n"):
        line = raw_line.rstrip("\r")
        if line.startswith("diff --git "):
            current = FileChange()
            changes.append(current)
            in_hunk = False
            match = GIT_HEADER_PATHS.match(line)
            if match is not None:
                current.old_path = normalize_path("a/" + match.group("old"))
                current.new_path = normalize_path("b/" + match.group("new"))
            continue
        if current is None:
            continue
        if not in_hunk:
            if line.startswith(("rename from ", "copy from ")):
                current.old_path = normalize_path(line.split(" from ", 1)[1])
            elif line.startswith(("rename to ", "copy to ")):
                current.new_path = normalize_path(line.split(" to ", 1)[1])
            elif line.startswith("--- "):
                current.old_path = normalize_path(line[4:])
            elif line.startswith("+++ "):
                current.new_path = normalize_path(line[4:])
            elif line.startswith("@@ "):
                in_hunk = True
            continue
        if line.startswith("@@ "):
            continue
        if line.startswith("+"):
            current.added.append(line[1:])
        elif line.startswith("-"):
            current.removed.append(line[1:])
    return changes


def find_violations(changes: Iterable[FileChange]) -> list[Violation]:
    """Return every gate violation found in the parsed changes."""
    violations: list[Violation] = []
    for change in changes:
        for path in sorted(p for p in change.paths if is_protected(p)):
            violations.append(Violation(path, "protected harness/gate file modified"))

        test_paths = [p for p in change.paths if is_test_file(p)]
        if not test_paths:
            continue
        path = change.display_path if is_test_file(change.display_path) else test_paths[0]

        for line in change.added:
            for pattern in WEAKENING_PATTERNS:
                if pattern in line:
                    violations.append(Violation(path, f"test-weakening pattern added: {pattern!r}"))
        deleted = sum(1 for line in change.removed if TEST_DEF_PATTERN.match(line))
        if deleted:
            violations.append(
                Violation(path, f"{deleted} test function definition(s) deleted ('def test_')")
            )
    return violations


def parse_labels(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {label.strip() for label in raw.split(",") if label.strip()}


def run_git(args: Sequence[str]) -> str:
    completed = subprocess.run(
        ["git", *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return completed.stdout


def git_diff(base: str, head: str) -> str:
    """Diff the merge base of base/head against head (pull-request-owned changes only)."""
    try:
        start = run_git(["merge-base", base, head]).strip() or base
    except subprocess.CalledProcessError:
        start = base
    return run_git(
        [
            "-c",
            "core.quotepath=off",
            "diff",
            "--no-color",
            "--no-ext-diff",
            "--find-renames",
            start,
            head,
            "--",
        ]
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Block protected-file edits and test weakening unless 'gate-change' is labeled."
        ),
    )
    parser.add_argument("--base", help="Base git ref of the pull request.")
    parser.add_argument("--head", help="Head git ref of the pull request.")
    parser.add_argument("--diff-file", help="Path to a unified diff file.")
    parser.add_argument("--labels", default="", help="Comma-separated pull request labels.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.diff_file is not None and (args.base is not None or args.head is not None):
        print(
            "test-integrity check: use either --diff-file or --base/--head, not both",
            file=sys.stderr,
        )
        return 1
    if args.diff_file is None and (args.base is None or args.head is None):
        print(
            "test-integrity check: provide --diff-file or both --base and --head",
            file=sys.stderr,
        )
        return 1

    try:
        if args.diff_file is not None:
            diff_text = Path(args.diff_file).read_text(encoding="utf-8")
        else:
            diff_text = git_diff(args.base, args.head)
    except (OSError, UnicodeDecodeError, subprocess.CalledProcessError) as exc:
        detail = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        print(f"test-integrity check: cannot obtain diff: {detail}", file=sys.stderr)
        return 1

    changes = parse_diff(diff_text)
    violations = find_violations(changes)
    labels = parse_labels(args.labels)

    if not violations:
        print(f"test-integrity check: {len(changes)} changed file(s), no violations")
        return 0

    if GATE_LABEL in labels:
        print(f"test-integrity check: {len(violations)} finding(s) allowed by '{GATE_LABEL}':")
        for violation in violations:
            print(f"  - {violation.path}: {violation.reason}")
        return 0

    print(f"test-integrity check: {len(violations)} violation(s):")
    for violation in violations:
        print(f"  - {violation.path}: {violation.reason}")
    print(f"The '{GATE_LABEL}' label is required for these changes and needs maintainer review.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
