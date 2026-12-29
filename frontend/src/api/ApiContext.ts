import { createContext, use } from "react";

import type { CasesApi } from "./cases";
import type { WorklistApi } from "./proposed/worklist";

export interface Api {
  cases: CasesApi;
  /** Not in the real API yet, so only the fixture build has it. */
  worklist?: WorklistApi;
  /** First part of every query key. Change it on a workspace switch. */
  workspaceId: string;
}

export const ApiContext = createContext<Api | undefined>(undefined);

export function useApi(): Api {
  const api = use(ApiContext);
  if (!api) throw new Error("Missing ApiContext");
  return api;
}
