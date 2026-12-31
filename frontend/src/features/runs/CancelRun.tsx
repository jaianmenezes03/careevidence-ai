import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type RefObject, useRef, useState } from "react";

import { useApi } from "../../api/ApiContext";
import { type ApiErrorKind, errorKind } from "../../api/errors";
import type { RunSnapshot } from "../../api/proposed/runEvents";
import type { RunsApi } from "../../api/proposed/runs";
import { worklistKeys } from "../../api/proposed/worklistQueries";
import { CommandFailure } from "../../shared/CommandFailure";
import { isDenied, isRefused } from "../../shared/QueryView";
import { isWorking } from "../../shared/runStatuses";
import { RunStatusBadge } from "../../shared/RunStatusBadge";
import { Button } from "../../shared/ui/Button";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { LongId } from "../../shared/ui/LongId";
import { runKey } from "./runQueries";

const cancelMessages: Partial<Record<ApiErrorKind, string>> = {
  unauthorized: "You are not signed in, or your role cannot cancel runs.",
  conflict: "It is no longer running.",
};

interface CancelRunProps {
  api: RunsApi;
  run: RunSnapshot;
  /** Takes the focus when the run ended by itself while the dialog was open. */
  fallbackFocus: RefObject<HTMLElement | null>;
}

/** Asks the server to stop the run. The run is cancelled only when the server says so. */
export function CancelRun({ api, run, fallbackFocus }: CancelRunProps) {
  const { workspaceId } = useApi();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const note = useRef<HTMLParagraphElement>(null);

  const { mutate, reset, data, error, variables, isPending } = useMutation({
    // Offline, it fails at once instead of cancelling by itself later.
    networkMode: "always",
    mutationFn: (idempotencyKey: string) => api.cancel(run.run_id, idempotencyKey),
    onSuccess: async () => {
      void client.invalidateQueries({ queryKey: worklistKeys.all(workspaceId) });
      // Still pending until the state of the server is on screen.
      await client.invalidateQueries({ queryKey: runKey(workspaceId, run.run_id) });
      setOpen(false);
    },
    onError: (failure) => {
      const kind = errorKind(failure);
      if (isDenied(kind)) void client.invalidateQueries({ queryKey: [workspaceId] });
      if (kind === "conflict") {
        void client.invalidateQueries({ queryKey: runKey(workspaceId, run.run_id) });
      }
    },
  });

  const refused = error ? isRefused(errorKind(error)) : false;
  const isRequested = run.cancel_requested || data !== undefined;
  const canCancel = isWorking(run.status) && !isRequested;
  const message = describe(run, isRequested);
  // The run changed by itself while the dialog was open.
  const isSettled = !canCancel && !isPending && !refused;

  return (
    <div className="mb-4">
      {canCancel && (
        <Button
          ref={button}
          onClick={() => {
            // An unanswered request stays, so trying again sends the same key.
            if (refused) reset();
            setOpen(true);
          }}
        >
          Cancel run
        </Button>
      )}
      {message && (
        <p ref={note} tabIndex={-1} className="outline-none">
          {message}
        </p>
      )}
      <ConfirmDialog
        open={open}
        onClose={() => {
          setOpen(false);
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          (note.current ?? button.current ?? fallbackFocus.current)?.focus();
        }}
        title="Cancel this run?"
        description="It stops at its next safe point and cannot continue. The case then needs a new run."
        closeLabel={isPending || error || isSettled ? "Close" : "Keep running"}
        action={
          (canCancel || isPending) &&
          !refused && (
            <Button
              variant="primary"
              // Not "disabled", which would drop the keyboard focus out of the dialog.
              aria-disabled={isPending}
              onClick={() => {
                if (!isPending) mutate(error ? variables : crypto.randomUUID());
              }}
            >
              {isPending ? "Requesting…" : error ? "Try again" : "Cancel run"}
            </Button>
          )
        }
      >
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-all [&_dt]:text-secondary">
          <dt>Case</dt>
          <dd>
            <LongId>{run.case_id}</LongId>
          </dd>
          <dt>Run</dt>
          <dd>
            <LongId>{run.run_id}</LongId>
          </dd>
          <dt>Status</dt>
          <dd>
            <RunStatusBadge status={run.status} />
          </dd>
        </dl>
        {isSettled ? (
          <p role="status">{message ?? "The run is no longer working, so nothing was sent."}</p>
        ) : (
          error && (
            <CommandFailure
              error={error}
              refused="The run was not cancelled."
              unconfirmed="The cancel request is not confirmed."
              retry="Trying again does not send a second request."
              messages={cancelMessages}
            />
          )
        )}
      </ConfirmDialog>
    </div>
  );
}

function describe({ status }: RunSnapshot, isRequested: boolean): string | undefined {
  if (status === "CANCELLED") return "The run was cancelled. What it did before that stays here.";
  if (!isRequested) return undefined;
  return isWorking(status)
    ? "The cancel request was accepted. The run stops at its next safe point."
    : "The run got to another status before the cancel request took effect.";
}
