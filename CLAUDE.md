@AGENTS.md
@docs/STATE.md

## Local Checks

Heavy tests run only in GitHub Actions. Before a push, run only lint, types and the unit tests of the changed files, with at most 2 workers. No full `poe check`, coverage or Playwright locally, unless the proof exists only here (`AGENTS.md`, section 3).

## Compact Instructions

When compacting, always preserve:
- Active phase/wave, branch names, and worktree paths
- Declared file ownership per task
- Unresolved review findings and failing check outputs
- Exact file paths and commands already verified
- Decisions and approvals given by the owner, and what is still waiting for them
