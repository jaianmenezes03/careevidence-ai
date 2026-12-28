#!/usr/bin/env python3
"""Validate Conventional Commits for pull request titles and commit messages.

Pure standard-library checker used by the trusted pull-request policy workflow.

Accepted header format::

    <type>[(scope)][!]: <subject>

The type is one of: feat, fix, docs, style, refactor, perf, test, build, ci,
chore, revert. The scope is optional and limited to lowercase letters, digits,
'.', '_', '-' and '/'. '!' marks a breaking change. The subject must be
non-empty and at most 72 characters. Only the first non-empty line (the header)
of each message is validated; bodies and footers are ignored.

Inputs may be combined; every supplied input must pass:

* --title TEXT          a pull request title.
* --message TEXT        a single commit message (repeatable).
* --commits-file PATH   commit messages separated by NUL bytes, or, when the
                        file has no NUL byte, one subject per line.
* --message-file PATH   the message file Git gives to a commit-msg hook. Comment lines
                        are ignored, and so is the message of a merge in progress,
                        because the pull request check skips merge commits too.

Exit codes: 0 when every input is valid, 1 otherwise (including usage errors).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ALLOWED_TYPES: tuple[str, ...] = (
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
)
MAX_SUBJECT_LENGTH = 72

HEADER_PATTERN = re.compile(
    r"^(?P<type>[A-Za-z]+)"
    r"(?:\((?P<scope>[^()]*)\))?"
    r"(?P<breaking>!)?"
    r":"
    r"(?P<separator> ?)(?P<subject>.*)$"
)
SCOPE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._/-]*$")


def header_of(message: str) -> str:
    """Return the first non-empty line of a commit message, or an empty string."""
    for line in message.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.strip():
            return line.rstrip()
    return ""


def validate_header(header: str) -> list[str]:
    """Return a list of problems with a Conventional Commits header (empty if valid)."""
    if not header.strip():
        return ["message is empty"]

    match = HEADER_PATTERN.match(header)
    if match is None:
        return ["does not match '<type>[(scope)][!]: <subject>'"]

    problems: list[str] = []
    commit_type = match.group("type")
    if commit_type not in ALLOWED_TYPES:
        problems.append(
            f"type '{commit_type}' is not allowed (allowed: {', '.join(ALLOWED_TYPES)})"
        )

    scope = match.group("scope")
    if scope is not None and SCOPE_PATTERN.match(scope) is None:
        problems.append(
            f"scope '{scope}' must be non-empty and use lowercase letters, digits, "
            "'.', '_', '-' or '/'"
        )

    if match.group("separator") != " ":
        problems.append("missing single space after ':'")

    subject = match.group("subject")
    if not subject.strip():
        problems.append("subject is empty")
    elif len(subject) > MAX_SUBJECT_LENGTH:
        problems.append(f"subject is {len(subject)} characters (maximum {MAX_SUBJECT_LENGTH})")
    return problems


def split_commits_file(content: str) -> list[str]:
    """Split a commits file into messages (NUL-separated, else one subject per line)."""
    if "\0" in content:
        chunks = content.split("\0")
    else:
        chunks = content.replace("\r\n", "\n").split("\n")
    return [chunk for chunk in chunks if chunk.strip()]


def read_message_file(path: Path) -> str:
    """Read a commit-msg file without the comment lines that Git removes later."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.startswith("#"))


def merge_in_progress() -> bool:
    """Return whether the commit being written is a merge."""
    command = ["git", "rev-parse", "--quiet", "--verify", "MERGE_HEAD"]
    return subprocess.run(command, check=False, capture_output=True).returncode == 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate Conventional Commits for PR titles and commit messages.",
    )
    parser.add_argument("--title", help="Pull request title to validate.")
    parser.add_argument(
        "--message",
        action="append",
        default=[],
        help="A commit message to validate (repeatable).",
    )
    parser.add_argument(
        "--commits-file",
        help="File with commit messages separated by NUL bytes, or one subject per line.",
    )
    parser.add_argument("--message-file", help="Message file passed to a commit-msg hook.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    inputs: list[tuple[str, str]] = []
    if args.title is not None:
        inputs.append(("PR title", args.title))
    for index, message in enumerate(args.message, start=1):
        inputs.append((f"--message #{index}", message))
    if args.commits_file is not None:
        path = Path(args.commits_file)
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"commit-message check: cannot read {path}: {exc}", file=sys.stderr)
            return 1
        for index, message in enumerate(split_commits_file(content), start=1):
            inputs.append((f"commit #{index}", message))

    if args.message_file is not None:
        path = Path(args.message_file)
        try:
            message = read_message_file(path)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"commit-message check: cannot read {path}: {exc}", file=sys.stderr)
            return 1
        if merge_in_progress():
            print("commit-message check: merge commit, not checked")
        else:
            inputs.append(("commit message", message))

    if not inputs:
        if args.message_file is not None:
            return 0
        if args.commits_file is None:
            print(
                "commit-message check: nothing to validate; "
                "pass --title, --message, --commits-file or --message-file",
                file=sys.stderr,
            )
            return 1
        print("commit-message check: 0 message(s) valid (commits file is empty)")
        return 0

    failures = 0
    for label, message in inputs:
        header = header_of(message)
        problems = validate_header(header)
        if problems:
            failures += 1
            print(f"FAIL {label}: {header!r}")
            for problem in problems:
                print(f"  - {problem}")

    if failures:
        print(
            f"commit-message check: {failures} invalid message(s). "
            "Expected '<type>[(scope)][!]: <subject>' with type in "
            f"{{{', '.join(ALLOWED_TYPES)}}}, a non-empty subject of at most "
            f"{MAX_SUBJECT_LENGTH} characters. Example: 'feat(api): add case run endpoint'."
        )
        return 1

    print(f"commit-message check: {len(inputs)} message(s) valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
