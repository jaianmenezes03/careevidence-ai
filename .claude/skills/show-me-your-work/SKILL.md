---
name: show-me-your-work
description: Use before finishing a task, opening a pull request, or reporting a verification result.
---

# Show Me Your Work

A task is not done because it looks done. It is done when real command output from the
current commit proves it. Before you finish a task, open a pull request, or report any
verification result, collect and show the evidence below.

## Required evidence

1. **Branch and commit.** Run `git status -sb` and `git rev-parse --short HEAD`. Report the
   branch, the short commit hash, and whether the working tree is clean. If the tree is dirty,
   say so and list the uncommitted files.
2. **Files changed.** Run `git diff --stat main...HEAD` (or `git show --stat HEAD` on `main`)
   and list every created, modified, or deleted file relevant to the task.
3. **Canonical gate.** Run `uv run poe check` and report its real exit code and a short summary
   of each step (ruff, ruff format, mypy --strict, import-linter, state-check, pytest with
   coverage). Never pipe the gate through `grep`, `tail`, or `head` in a way that hides its exit
   code; if you filter output, capture the exit code separately (`set -o pipefail` or `$?`).
4. **Task-specific checks.** Run any additional command required by the task (for example
   `uv run poe migrate-check`, `uv run poe data-fixture`, or `uv run poe worker-ping`) and quote
   the observed output.
5. **Gaps and unverified items.** Explicitly list everything that was not run or could not be
   verified (missing services, unavailable Docker or GPU, commands that belong to a later
   phase), and why. Never describe a blocked or skipped check as passing.

## Rules

- Use output produced in this session against the current commit. Do not reuse stale output
  from an earlier commit or from memory.
- Quote exact numbers from the output; never estimate, round up, or invent metrics.
- If any required check fails, report the failure with its output and do not claim completion.
- Keep the evidence concise: command, exit code, key lines.
