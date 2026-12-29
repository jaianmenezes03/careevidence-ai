import { generatePath, Link } from "react-router";

import { EVIDENCE_PATH, RUN_PARAM } from "../../app/screens";

/** Without a run, the review screen explains what is missing. */
export function ReviewLink({ caseId, runId }: { caseId: string; runId?: string }) {
  return (
    <Link
      to={{
        pathname: generatePath(EVIDENCE_PATH, { caseId }),
        search: runId ? new URLSearchParams({ [RUN_PARAM]: runId }).toString() : "",
      }}
      className="inline-flex min-h-11 items-center text-forest underline underline-offset-4"
    >
      Open evidence review
    </Link>
  );
}
