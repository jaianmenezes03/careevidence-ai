import type { RunStatus } from "../api/proposed/worklist";

/** The server works on the run, or will. Nobody has to act. */
export const isWorking = (status: RunStatus) => status === "QUEUED" || status === "RUNNING";

/** The run never changes again. */
export const hasEnded = (status: RunStatus) => !isWorking(status) && status !== "AWAITING_REVIEW";
