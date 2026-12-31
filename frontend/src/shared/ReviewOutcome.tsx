import type { Draft } from "../api/proposed/drafts";
import { isWorking } from "./runStatuses";

/** What became of a draft that nobody can decide about now. */
export function ReviewOutcome({ draft: { status, draft_revision: revision } }: { draft: Draft }) {
  if (isWorking(status)) {
    return <p>A new revision is being prepared. This page looks for it every few seconds.</p>;
  }
  if (status === "FINALIZED") {
    return (
      <p>
        A person reviewed revision {revision} of this documentation draft. This is not a clinical or
        payer approval.
      </p>
    );
  }
  if (status === "REJECTED") {
    return <p>This draft was rejected. It cannot be reviewed again.</p>;
  }
  return null;
}
