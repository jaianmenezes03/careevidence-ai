import type { FailureReason } from "./stages";

const reasons: Record<FailureReason, string> = {
  timeout: "it took too long",
  rate_limited: "it refused more requests",
  runtime_error: "it stopped with an error",
  malformed_output: "its answer was not valid",
};

export const failureText = (reason: FailureReason, elapsedMs: number) =>
  `${reasons[reason]}, after ${String(Math.round(elapsedMs))} ms`;
