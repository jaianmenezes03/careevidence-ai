import {
  type MutationState,
  useMutation,
  useMutationState,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRef, useState } from "react";
import { generatePath, Navigate } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { Case, RunAccepted } from "../../api/cases";
import { type ApiErrorKind, errorKind } from "../../api/errors";
import { worklistKeys, worklistQueries } from "../../api/proposed/worklistQueries";
import {
  caseKeys,
  type CreateRunCommand,
  createRunMutation,
  newRunCommand,
} from "../../api/queries";
import { RUN_PATH } from "../../app/screens";
import { CommandFailure } from "../../shared/CommandFailure";
import { isDenied, isRefused } from "../../shared/QueryView";
import { hasEnded } from "../../shared/runStatuses";
import { Button } from "../../shared/ui/Button";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { LongId } from "../../shared/ui/LongId";
import { Timestamp } from "../../shared/ui/Timestamp";
import { AcceptedRun } from "./AcceptedRun";

// The API has no list of configurations yet (GAP-15). This is the one named in the spec.
const CONFIGURATION_ID = "baseline-hybrid-v1";

type StartState = MutationState<RunAccepted, Error, CreateRunCommand>;

/** The API also answers 401 when the role may read the case but not start a run. */
const startMessages: Partial<Record<ApiErrorKind, string>> = {
  unauthorized: "You are not signed in, or your role cannot start runs.",
};

/** The last command, while its result is unknown. Sending it again cannot create a second run. */
function unansweredCommand(last: StartState | undefined): CreateRunCommand | undefined {
  const answered = last?.data ?? (last?.error && isRefused(errorKind(last.error)));
  return answered ? undefined : last?.variables;
}

export function StartRun({ item }: { item: Case }) {
  const { cases, runs, worklist, workspaceId } = useApi();
  const client = useQueryClient();
  const { mutate } = useMutation({
    ...createRunMutation(cases, workspaceId, item.case_id),
    onSuccess: () => {
      // The case moves to another queue.
      void client.invalidateQueries({ queryKey: worklistKeys.all(workspaceId) });
    },
    onError: (error) => {
      // Access may have ended, so what is on screen is checked again.
      if (isDenied(errorKind(error))) {
        void client.invalidateQueries({ queryKey: [workspaceId] });
      }
    },
  });
  // Read from the cache, so it survives closing the details or opening another case.
  const last = useMutationState({
    filters: { mutationKey: caseKeys.startRun(workspaceId, item.case_id), exact: true },
    select: (mutation) => mutation.state as StartState,
  }).at(-1);
  /** What the open dialog shows, and exactly what is sent. */
  const [command, setCommand] = useState<CreateRunCommand>();
  const startButton = useRef<HTMLButtonElement>(null);
  const result = useRef<HTMLElement>(null);

  const { data: progress } = useQuery(worklistQueries.detail(worklist, workspaceId, item.case_id));
  const accepted = last?.data;
  const isOver =
    accepted !== undefined &&
    progress?.latest_run_id === accepted.run_id &&
    progress.run_status !== null &&
    hasEnded(progress.run_status);
  /** The accepted run, until it ends and the case can have another one. */
  const run = isOver ? undefined : accepted;
  const pending = last?.status === "pending";
  const isCurrent = last?.variables?.idempotencyKey === command?.idempotencyKey;
  const error = isCurrent ? last?.error : undefined;
  const refused = error ? isRefused(errorKind(error)) : false;

  const openDialog = () => {
    setCommand(
      unansweredCommand(last) ??
        newRunCommand(item.case_id, {
          // Today the policy family of a case is the ID of its policy.
          policy_id: item.policy_family,
          as_of: new Date().toISOString(),
          configuration_id: CONFIGURATION_ID,
        }),
    );
  };

  // Only from the open dialog: a person who closed it stays where they are.
  if (runs && command && run && isCurrent) {
    return <Navigate to={generatePath(RUN_PATH, { runId: run.run_id })} />;
  }

  return (
    <div aria-live="polite" className="w-full">
      {run ? (
        <AcceptedRun ref={result} run={run} hasUpdates={runs !== undefined} />
      ) : (
        <Button ref={startButton} variant="primary" onClick={openDialog}>
          {pending ? "Starting the run…" : "Start run"}
        </Button>
      )}
      <ConfirmDialog
        open={Boolean(command) && !run}
        onClose={() => {
          setCommand(undefined);
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          (result.current ?? startButton.current)?.focus();
        }}
        title="Start a run?"
        description="It queues a documentation run with these exact inputs. A person must review the result."
        closeLabel={pending || error ? "Close" : "Cancel"}
        action={
          !refused && (
            <Button
              variant="primary"
              // Not "disabled", which would drop the keyboard focus out of the dialog.
              aria-disabled={pending}
              onClick={() => {
                if (command && !pending) mutate(command);
              }}
            >
              {pending ? "Starting…" : error ? "Try again" : "Start run"}
            </Button>
          )
        }
      >
        {command && (
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-words [&_dt]:text-secondary">
            <dt>Case</dt>
            <dd>
              <LongId>{command.caseId}</LongId>
            </dd>
            <dt>Policy</dt>
            <dd>{command.request.policy_id}</dd>
            <dt>Records as of</dt>
            <dd>
              <Timestamp value={command.request.as_of} />
            </dd>
            <dt>Configuration</dt>
            <dd>{command.request.configuration_id}</dd>
          </dl>
        )}
        {!worklist && (
          <p className="text-secondary">
            Runs started before this page was loaded are not shown, because the API does not list
            them yet.
          </p>
        )}
        {error && (
          <CommandFailure
            error={error}
            refused="The run did not start."
            unconfirmed="The start of the run is not confirmed."
            retry="Trying again does not create a second run."
            messages={startMessages}
          />
        )}
      </ConfirmDialog>
    </div>
  );
}
