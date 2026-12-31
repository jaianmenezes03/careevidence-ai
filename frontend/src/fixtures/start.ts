import { http, HttpResponse } from "msw";
import { setupWorker } from "msw/browser";

import type { Draft } from "../api/proposed/drafts";
import type { RunStatus } from "../api/proposed/worklist";
import { createDraftHandlers } from "./drafts";
import { evaluationHandlers } from "./evaluations";
import { createEvidenceGraphHandlers } from "./evidenceGraph";
import { retrievalHandlers } from "./retrieval";
import { createRunFixtures } from "./runs";
import { createWorklistHandlers } from "./worklist";

/** Long enough to see that a requested cancel is not a cancelled run. */
const CANCEL_MS = 4_000;

export async function startFixtures(): Promise<void> {
  const statuses = new Map<string, RunStatus>();
  const changedDrafts = new Map<string, Draft>();
  const runs = createRunFixtures({
    onCancelRequested: (runId) => {
      setTimeout(() => {
        runs.finishCancel(runId);
      }, CANCEL_MS);
    },
    onCancelled: (runId, status) => statuses.set(runId, status),
  });
  await setupWorker(
    ...createDraftHandlers((draft) => {
      statuses.set(draft.run_id, draft.status);
      changedDrafts.set(draft.run_id, draft);
      runs.updateDraft(draft);
    }, runs.isCancelled),
    ...createEvidenceGraphHandlers(changedDrafts),
    ...retrievalHandlers,
    ...evaluationHandlers,
    ...createWorklistHandlers(statuses, runs.accept),
    ...runs.handlers,
    // An API call without a fixture must fail, never reach a real server.
    http.all("*/v1/*", () => HttpResponse.error()),
  ).start({ quiet: true, onUnhandledFrame: "bypass" });
}
