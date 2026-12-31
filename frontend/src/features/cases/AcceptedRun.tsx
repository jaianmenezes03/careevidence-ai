import type { Ref } from "react";

import type { RunAccepted } from "../../api/cases";
import { Badge } from "../../shared/ui/Badge";
import { RunLink } from "./RunLink";

interface AcceptedRunProps {
  ref: Ref<HTMLElement>;
  run: RunAccepted;
  /** The run screen has the current status. */
  hasUpdates: boolean;
}

/** The answer to the start of a run. Its status is the one of that moment. */
export function AcceptedRun({ ref, run, hasUpdates }: AcceptedRunProps) {
  return (
    <section
      ref={ref}
      tabIndex={-1}
      aria-labelledby="accepted-run"
      className="flex flex-col items-start gap-2 rounded-sm border border-line bg-surface p-4"
    >
      <h3 id="accepted-run">Run accepted</h3>
      <Badge tone="info">{run.status}</Badge>
      <p className="break-all">{run.run_id}</p>
      {run.warnings.map((warning) => (
        <p key={warning}>{warning}</p>
      ))}
      <p className="text-secondary">
        This is the status when the run was accepted.{" "}
        {hasUpdates
          ? "The live execution has the current one."
          : "The progress of the case has the latest one."}
      </p>
      <RunLink runId={run.run_id} />
    </section>
  );
}
