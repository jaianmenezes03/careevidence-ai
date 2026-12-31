import type { FetchStatus } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { ApiError, type ApiErrorKind } from "../api/errors";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";

export const errorMessages: Record<ApiErrorKind, string> = {
  unauthorized: "You are not signed in to this workspace.",
  "not-found": "It does not exist, or you do not have access to it.",
  conflict: "It changed while this page was open.",
  invalid: "The API refused this request.",
  "rate-limited": "Too many requests. Wait a moment and try again.",
  unavailable: "The API is unavailable right now.",
  network: "The API could not be reached.",
  contract: "The API sent an answer this page does not understand.",
  unexpected: "The API failed to answer.",
};

/** Access may have been removed, so data loaded before must not stay on screen. */
export const isDenied = (kind: ApiErrorKind) => kind === "unauthorized" || kind === "not-found";

/** The API answered that a command did nothing. After any other failure, it may have worked. */
export const isRefused = (kind: ApiErrorKind) =>
  isDenied(kind) || kind === "conflict" || kind === "invalid";

interface QueryViewProps<T> {
  /** Any query, also one that loads page by page. */
  query: {
    data: T | undefined;
    error: Error | null;
    isFetching: boolean;
    fetchStatus: FetchStatus;
    refetch: () => Promise<unknown>;
  };
  /** What is loading, as in "case list". */
  subject: string;
  children: (data: T) => ReactNode;
}

/** One place for the loading, offline, denied, error and outdated states of a query. */
export function QueryView<T>({ query, subject, children }: QueryViewProps<T>) {
  const { data, error, isFetching, fetchStatus, refetch } = query;
  if (error) {
    const known = error instanceof ApiError ? error : undefined;
    const kind = known?.kind ?? "unexpected";
    const denied = isDenied(kind);
    const outdated = data !== undefined && !denied;
    return (
      <>
        <div role="alert" className="mb-4 flex flex-col items-start gap-2">
          <Badge tone={outdated ? "warning" : "danger"}>
            {outdated ? "May be outdated" : denied ? "No access" : "Error"}
          </Badge>
          <p>
            Could not {outdated ? "update" : "load"} the {subject}. {errorMessages[kind]}
          </p>
          {known?.problem && (
            <p className="break-all text-secondary">Reference: {known.problem.trace_id}</p>
          )}
          {!denied && (
            <Button
              disabled={isFetching}
              onClick={() => {
                void refetch();
              }}
            >
              Try again
            </Button>
          )}
        </div>
        {outdated && children(data)}
      </>
    );
  }
  if (data === undefined) {
    return (
      <p role="status" className="text-secondary">
        {fetchStatus === "paused"
          ? `You are offline. The ${subject} loads when the connection returns.`
          : `Loading the ${subject}…`}
      </p>
    );
  }
  return children(data);
}
