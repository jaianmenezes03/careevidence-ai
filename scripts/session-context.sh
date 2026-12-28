#!/bin/sh
# Printed by the SessionStart hook, so that a short prompt is enough after /clear.
# The next task comes before the long files, because long hook output can be cut.
cd "$(git rev-parse --show-toplevel)" || exit 0
git status -sb
git worktree list
git log --oneline -5

# The active plan is the first docs/plans/ file on the "Active Phase" line of STATE.md.
plan=$(sed -n '/\*\*Active Phase:\*\*/s/.*\(docs\/plans\/[A-Za-z0-9._-]*\.md\).*/\1/p' docs/STATE.md 2>/dev/null | head -n 1)
echo "--- next task (${plan:-no active plan in docs/STATE.md}) ---"
if [ -f "$plan" ]; then
  # First open box under "## Order"; the task text is under its own heading.
  task=$(awk '{ sub(/\r$/, "") } /^## /{ order = ($0 == "## Order") } order && /^- \[ \] T[0-9]+/{ print $4; exit }' "$plan")
  if [ -n "$task" ]; then
    awk -v head="### $task." '/^##/{ show = (index($0, head) == 1) } show' "$plan"
  else
    echo "No open task under '## Order'."
  fi
fi

for state in docs/STATE.md docs/frontend/STATE.md; do
  [ -f "$state" ] && { echo "--- $state ---"; cat "$state"; }
done
tail -n 3 .claude/hook-errors.log 2>/dev/null
exit 0
