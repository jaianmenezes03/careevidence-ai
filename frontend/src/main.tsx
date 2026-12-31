import "./styles/index.css";

import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { type Api, ApiContext } from "./api/ApiContext";
import { createCasesApi } from "./api/cases";
import { createEvidenceApi } from "./api/evidence";
import { createQueryClient } from "./api/queries";
import { createRoutes } from "./app/routes";

const container = document.getElementById("root");
if (!container) {
  throw new Error("Missing #root element");
}

const proposed: Partial<
  Pick<
    Api,
    | "audit"
    | "drafts"
    | "evidence"
    | "evaluations"
    | "evidenceGraph"
    | "permissions"
    | "recording"
    | "retrieval"
    | "runs"
    | "usage"
    | "worklist"
  >
> = {};

// Vite replaces MODE at build time, so the live build drops this import entirely.
if (import.meta.env.MODE === "fixture") {
  const { startFixtures } = await import("./fixtures/start");
  await startFixtures();
  const { createAuditApi } = await import("./api/proposed/audit");
  proposed.audit = createAuditApi(window.location.origin);
  const { createDraftsApi } = await import("./api/proposed/drafts");
  proposed.drafts = createDraftsApi(window.location.origin);
  const { anyEvidenceSchema } = await import("./api/proposed/recordEvidence");
  proposed.evidence = createEvidenceApi(window.location.origin, { schema: anyEvidenceSchema });
  const { createEvaluationsApi } = await import("./api/proposed/evaluations");
  proposed.evaluations = createEvaluationsApi(window.location.origin);
  const { createEvidenceGraphApi } = await import("./api/proposed/evidenceGraph");
  proposed.evidenceGraph = createEvidenceGraphApi(window.location.origin);
  const { createPermissionsApi } = await import("./api/proposed/permissions");
  proposed.permissions = createPermissionsApi(window.location.origin);
  const { createRetrievalApi } = await import("./api/proposed/retrieval");
  proposed.retrieval = createRetrievalApi(window.location.origin);
  const { createRunsApi } = await import("./api/proposed/runs");
  proposed.runs = createRunsApi(window.location.origin);
  proposed.recording = (await import("./fixtures/runEvents")).recording;
  const { createUsageApi } = await import("./api/proposed/usage");
  proposed.usage = createUsageApi(window.location.origin);
  const { createWorklistApi } = await import("./api/proposed/worklist");
  proposed.worklist = createWorklistApi(window.location.origin);
}

const router = createBrowserRouter(createRoutes(import.meta.env.MODE === "fixture"));

// Created after the fixtures start: the client keeps the fetch it finds here. The API has no
// session endpoint yet (GAP-04), so one page load is one workspace.
const api: Api = {
  cases: createCasesApi(window.location.origin),
  evidence: createEvidenceApi(window.location.origin),
  workspaceId: "current",
  ...proposed,
};

createRoot(container).render(
  <StrictMode>
    <QueryClientProvider client={createQueryClient()}>
      <ApiContext value={api}>
        <RouterProvider router={router} />
      </ApiContext>
    </QueryClientProvider>
  </StrictMode>,
);
