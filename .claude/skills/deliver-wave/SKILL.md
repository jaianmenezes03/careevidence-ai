---
name: deliver-wave
description: Checklist for closing a phase or wave, preparing its pull request, and handing off cleanly.
disable-model-invocation: true
---

# Deliver Wave

Use this checklist when closing a phase or wave of work. Complete every item in order and
record the observed result of each one.

## 1. Scope check

- Compare the delivered work with the active phase plan in `docs/plans/` and the acceptance
  criteria in `docs/ROADMAP.md`.
- Confirm that every changed file is within the declared ownership of this task.
- Confirm that no phase is marked complete without verifiable evidence of working behavior.

## 2. Quality gate

- Run `uv run poe check` and confirm exit code 0.
- Never mask exit codes behind `grep`, `tail`, or `head`. If output is filtered, preserve the
  real exit code (`set -o pipefail`, or check `$?` right after the command).
- Run any phase-specific verification commands and record their output.
- List blocked or unverified checks explicitly; do not report them as passing.

## 3. Documentation

- Update `docs/STATE.md` and keep it at or below 60 lines (enforced by `state-check`).
- Update `docs/VERIFICATION.md` with the exact observed command outputs for this phase.
- Add generalizable lessons to `docs/LESSONS.md` only when they apply beyond this task.

## 4. Commit

- Commit locally with a Conventional Commits message.
- Never use `--no-verify` and never force-push.
- Never push, open a public asset, or incur paid costs without explicit owner authorization.

## 5. Pull request and merge gate

- Never chain `gh pr checks && gh pr merge`.
- Inspect checks explicitly with `gh pr checks --json name,state` and require every check to be
  `SUCCESS`. Any pending, failing, or skipped required check blocks the merge.
- If a `gate-change` label is requested, inspect the diff first and confirm that no gate was
  loosened and that all other checks are green.
- Merge only with explicit owner approval, and only with
  `gh pr merge --match-head-commit <sha>` pinned to the inspected head commit.

## 6. Handoff

- Report the branch, commit hash, files changed, gate results, and remaining gaps.
- After the delivery is closed and synchronized with `main`, recommend `/clear` followed by a
  minimal prompt such as "continue with the next task", so that `SessionStart`, `CLAUDE.md`,
  `docs/STATE.md`, and `docs/plans/` restore the context.
