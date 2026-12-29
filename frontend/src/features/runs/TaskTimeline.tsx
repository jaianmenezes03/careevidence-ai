import { useSearchParams } from "react-router";

import type { RunSnapshot } from "../../api/proposed/runEvents";
import { Badge } from "../../shared/ui/Badge";
import { cn } from "../../shared/ui/cn";
import { AttemptTable } from "./AttemptTable";
import { TASK_PARAM, withTask } from "./eventFilter";
import { LaneLegend, TaskLane, TimeScale } from "./TaskLane";
import { taskStatuses } from "./taskStatuses";
import { buildTimeline, buildTree, formatDuration, type TaskNode } from "./timeline";

const INDENT_PX = 20;
// Beside the names on a wide screen, below each name on a narrow one.
const row = "grid gap-x-6 gap-y-1 compact:grid-cols-[340px_minmax(0,1fr)] compact:items-center";

/** The tree of tasks, with the attempts of each one on the same scale of time. */
export function TaskTimeline({ run }: { run: RunSnapshot }) {
  const [params, setParams] = useSearchParams();
  const selected = params.get(TASK_PARAM);
  const timeline = buildTimeline(run);

  const renderNodes = (nodes: TaskNode[], depth = 0) =>
    nodes.map(({ task, children }) => {
      const { label, tone } = taskStatuses[task.status];
      const isSelected = task.task_id === selected;
      return (
        <li key={task.task_id}>
          <div className={cn(row, "border-b border-line py-1", isSelected && "bg-sage")}>
            <div style={{ paddingLeft: depth * INDENT_PX }}>
              <button
                type="button"
                aria-pressed={isSelected}
                onClick={() => {
                  setParams((current) => withTask(current, isSelected ? null : task.task_id), {
                    preventScrollReset: true,
                    replace: true,
                  });
                }}
                className="flex min-h-9 w-full flex-wrap items-center gap-x-3 gap-y-1 rounded-sm px-2 py-1 text-left -outline-offset-2 hover:bg-surface-subtle pointer-coarse:min-h-11"
              >
                <span className="min-w-0 flex-1 break-words">{task.role}</span>
                <Badge tone={tone}>{label}</Badge>
              </button>
            </div>
            <TaskLane
              spans={timeline.spans.filter((span) => span.task === task)}
              length={timeline.length}
            />
          </div>
          {children.length > 0 && <ul>{renderNodes(children, depth + 1)}</ul>}
        </li>
      );
    });

  if (run.tasks.length === 0) return null;
  return (
    <section aria-labelledby="tasks" className="mb-8">
      <h2 id="tasks">Tasks</h2>
      <p className="mb-3 text-secondary">
        {timeline.spans.length > 0
          ? `${formatDuration(timeline.length)} from the first start to the last known time. `
          : "No task has started. "}
        Choose a task to see only its events.
      </p>
      {timeline.spans.length > 0 && (
        <div className={row}>
          <TimeScale length={timeline.length} className="compact:col-start-2" />
        </div>
      )}
      <ul aria-labelledby="tasks" className="border-t border-line">
        {renderNodes(buildTree(run.tasks))}
      </ul>
      {timeline.spans.length > 0 && (
        <>
          <LaneLegend spans={timeline.spans} />
          <AttemptTable spans={timeline.spans} />
        </>
      )}
    </section>
  );
}
