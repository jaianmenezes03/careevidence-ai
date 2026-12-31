import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { createMemoryRouter, type RouteObject } from "react-router";
import { RouterProvider } from "react-router/dom";
import { vi } from "vitest";

import { ApiContext } from "../api/ApiContext";
import type { CasesApi } from "../api/cases";
import type { EvidenceApi } from "../api/evidence";
import type { AuditApi } from "../api/audit";
import type { DraftsApi } from "../api/proposed/drafts";
import type { EvaluationsApi } from "../api/proposed/evaluations";
import type { EvidenceGraphApi } from "../api/evidenceGraph";
import type { PermissionsApi } from "../api/permissions";
import type { RetrievalApi } from "../api/proposed/retrieval";
import type { RunsApi } from "../api/proposed/runs";
import type { UsageApi } from "../api/proposed/usage";
import type { Recording } from "../api/proposed/runEvents";
import { createQueryClient } from "../api/queries";
import { createRoutes } from "./routes";

const never = () => new Promise<never>(() => undefined);
const silentApi: CasesApi = { list: never, get: never, createRun: never };
const silentEvidence: EvidenceApi = { get: never, getContent: never };
const silentGraph: EvidenceGraphApi = { get: never };
const silentAudit: AuditApi = { list: never };
const silentPermissions: PermissionsApi = { get: never };

/** Only polling, as when a proxy holds the live events: the connection never opens. */
export const withoutStream = (runs: RunsApi): RunsApi => ({
  ...runs,
  stream: (_runId, _after, _handlers, signal) =>
    new Promise((_, reject) => {
      signal.addEventListener("abort", () => {
        reject(new Error("aborted"));
      });
    }),
});

interface OpenOptions {
  fixture?: boolean;
  screens?: RouteObject[];
  /** Without one, every request stays pending. */
  cases?: CasesApi;
  evidence?: EvidenceApi;
  evidenceGraph?: EvidenceGraphApi;
  audit?: AuditApi;
  permissions?: PermissionsApi;
  /** As in the fixture build. Without one, the screens work as in the live build. */
  drafts?: DraftsApi;
  evaluations?: EvaluationsApi;
  retrieval?: RetrievalApi;
  runs?: RunsApi;
  usage?: UsageApi;
  recording?: Recording;
  desktop?: boolean;
}

/** Renders the whole application at an address, for tests. */
export function openApp(path: string, options: OpenOptions = {}) {
  const {
    fixture = false,
    screens,
    cases = silentApi,
    evidence = silentEvidence,
    evidenceGraph = silentGraph,
    audit = silentAudit,
    drafts,
    evaluations,
    permissions = silentPermissions,
    retrieval,
    runs,
    usage,
    recording,
    desktop = true,
  } = options;
  // jsdom has no media queries.
  window.matchMedia = vi.fn(() => Object.assign(new EventTarget(), { matches: desktop }) as never);
  const router = createMemoryRouter(createRoutes(fixture, screens), { initialEntries: [path] });
  const client = createQueryClient();
  // Automatic retries are tested with the queries; here they would only slow the tests.
  client.setDefaultOptions({ queries: { retry: false } });
  render(
    <QueryClientProvider client={client}>
      <ApiContext
        value={{
          cases,
          evidence,
          evidenceGraph,
          workspaceId: "test",
          audit,
          ...(drafts && { drafts }),
          ...(evaluations && { evaluations }),
          permissions,
          ...(retrieval && { retrieval }),
          ...(runs && { runs }),
          ...(usage && { usage }),
          ...(recording && { recording }),
        }}
      >
        <RouterProvider router={router} />
      </ApiContext>
    </QueryClientProvider>,
  );
  return Object.assign(router, { client });
}
