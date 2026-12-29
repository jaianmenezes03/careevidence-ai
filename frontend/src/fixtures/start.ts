import { http, HttpResponse } from "msw";
import { setupWorker } from "msw/browser";

import { createDraftHandlers } from "./drafts";
import { createWorklistHandlers } from "./worklist";

export async function startFixtures(): Promise<void> {
  await setupWorker(
    ...createDraftHandlers(),
    ...createWorklistHandlers(),
    // An API call without a fixture must fail, never reach a real server.
    http.all("*/v1/*", () => HttpResponse.error()),
  ).start({ quiet: true, onUnhandledFrame: "bypass" });
}
