import { createContext, use } from "react";

import type { AuditApi } from "./audit";
import type { Recording } from "./proposed/runEvents";
import type { CasesApi } from "./cases";
import type { EvidenceApi } from "./evidence";
import type { DraftsApi } from "./proposed/drafts";
import type { EvaluationsApi } from "./proposed/evaluations";
import type { EvidenceGraphApi } from "./evidenceGraph";
import type { PermissionsApi } from "./permissions";
import type { RetrievalApi } from "./proposed/retrieval";
import type { RunsApi } from "./proposed/runs";
import type { UsageApi } from "./proposed/usage";

export interface Api {
  audit: AuditApi;
  cases: CasesApi;
  evidence: EvidenceApi;
  evidenceGraph: EvidenceGraphApi;
  permissions: PermissionsApi;
  /** Not in the real API yet, so only the fixture build has it. */
  drafts?: DraftsApi;
  evaluations?: EvaluationsApi;
  retrieval?: RetrievalApi;
  runs?: RunsApi;
  usage?: UsageApi;
  /** Not from a server: one recorded run, for the replay. */
  recording?: Recording;
  /** First part of every query key. Change it on a workspace switch. */
  workspaceId: string;
}

export const ApiContext = createContext<Api | undefined>(undefined);

export function useApi(): Api {
  const api = use(ApiContext);
  if (!api) throw new Error("Missing ApiContext");
  return api;
}
