import type { Ref } from "react";
import { generatePath, Link } from "react-router";

import type { RunAccepted } from "../../api/cases";
import { RUN_PATH } from "../../app/screens";
import { Badge } from "../../shared/ui/Badge";

interface AcceptedRunProps {
  ref: Ref<HTMLElement>;
  run: RunAccepted;
}

/** The answer to the start of a run. Its status is the one of that moment. */
export function AcceptedRun({ ref, run }: AcceptedRunProps) {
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
        This is the status when the run was accepted. The API does not provide updates yet.
      </p>
      <Link
        to={generatePath(RUN_PATH, { runId: run.run_id })}
        className="inline-flex min-h-11 items-center text-forest underline underline-offset-4"
      >
        Open live execution
      </Link>
    </section>
  );
}
