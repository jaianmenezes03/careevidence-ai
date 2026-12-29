import { http, HttpResponse } from "msw";
import { setupWorker } from "msw/browser";

import type { RunStatus } from "../api/proposed/worklist";
import { createDraftHandlers } from "./drafts";
import { createRunFixtures } from "./runs";
import { createWorklistHandlers } from "./worklist";

export async function startFixtures(): Promise<void> {
  const reviewed = new Map<string, RunStatus>();
  const runs = createRunFixtures();
  await setupWorker(
    ...createDraftHandlers((draft) => {
      reviewed.set(draft.run_id, draft.status);
      runs.updateDraft(draft);
    }),
    ...createWorklistHandlers(reviewed, runs.accept),
    ...runs.handlers,
    // An API call without a fixture must fail, never reach a real server.
    http.all("*/v1/*", () => HttpResponse.error()),
  ).start({ quiet: true, onUnhandledFrame: "bypass" });
}
