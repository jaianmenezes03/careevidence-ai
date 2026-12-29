#!/bin/sh
# Printed by the SessionStart hook, so that a short prompt is enough after /clear.
# The next task comes before the state file, because long hook output can be cut.
root=$(git rev-parse --show-toplevel) || exit 0
cd "$root" || exit 0
git status -sb
git worktree list
git log --oneline -5

# Each lane has its own state file. The branch decides, then the worktree folder;
# a name that says nothing about a lane means backend.
branch=$(git symbolic-ref --quiet --short HEAD)
lane=backend
for name in "${branch##*/}" "${root##*/}"; do
  case "$name" in
    h2-*) lane=backend ;;
    fe-* | frontend | frontend-*) lane=frontend ;;
    h3-*) lane=h3 ;;
    h4-* | h5-* | h45-*) lane=h45 ;;
    h6-*) lane=h6 ;;
    *) continue ;;
  esac
  break
done
case "$lane" in
  frontend) state=docs/frontend/STATE.md default_plan=docs/plans/FE-plan.md ;;
  h3) state=docs/plans/H3-STATE.md default_plan=docs/plans/H3-plan.md ;;
  h45) state=docs/plans/H45-STATE.md default_plan=docs/plans/H4-plan.md ;;
  h6) state=docs/plans/H6-STATE.md default_plan=docs/plans/H6-plan.md ;;
  *) state=docs/STATE.md default_plan= ;; # the backend plan changes with the phase
esac
echo "--- lane: $lane ---"

# The active plan is the first one that the state file names, or the default of the lane.
plan=$(grep -o 'docs/plans/[A-Za-z0-9._-]*-plan\.md' "$state" 2>/dev/null | head -n 1)
[ -z "$plan" ] && [ -f "$state" ] && plan=$default_plan
echo "--- next task (${plan:-no active plan in $state}) ---"
if [ -f "$plan" ]; then
  # First open box under "## Order" of the plan, or under "## Tasks" of the state file.
  # The task text is under its own heading in the plan.
  boxes=$(awk '{ sub(/\r$/, "") } /^## /{ list = ($0 == "## Order" || $0 == "## Tasks") } list && /^- \[[ x]\] T[0-9]+/' "$plan" "$state")
  task=$(printf '%s\n' "$boxes" | awk '/^- \[ \]/{ print $4; exit }')
  if [ -n "$task" ]; then
    awk -v head="### $task." '/^##/{ show = (index($0, head) == 1) } show' "$plan"
  elif [ -n "$boxes" ]; then
    echo "No open task in the list."
  else
    echo "No task list with boxes. The next task is in $state."
  fi
fi

[ -f "$state" ] && { echo "--- $state ---"; cat "$state"; }
tail -n 3 .claude/hook-errors.log 2>/dev/null
exit 0
