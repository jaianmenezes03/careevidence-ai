import type { ReactNode } from "react";
import { generatePath, Link } from "react-router";

import type { RunSnapshot } from "../../api/proposed/runEvents";
import { CITATION_PARAM, EVIDENCE_PATH, REQUIREMENT_PARAM, RUN_PARAM } from "../../app/screens";

interface DraftLinkProps {
  run: RunSnapshot;
  requirementId?: string;
  evidenceId?: string;
  children: ReactNode;
}

/** Opens the draft of the run in the evidence review, at one requirement or citation if given. */
export function DraftLink({ run, requirementId, evidenceId, children }: DraftLinkProps) {
  const search = new URLSearchParams({ [RUN_PARAM]: run.run_id });
  if (requirementId) search.set(REQUIREMENT_PARAM, requirementId);
  if (evidenceId) search.set(CITATION_PARAM, evidenceId);
  return (
    <Link
      to={{
        pathname: generatePath(EVIDENCE_PATH, { caseId: run.case_id }),
        search: search.toString(),
      }}
      className="inline-flex min-h-6 items-center break-all text-forest underline underline-offset-4 pointer-coarse:min-h-11"
    >
      {children}
    </Link>
  );
}
