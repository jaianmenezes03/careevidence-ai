import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useApi } from "../../api/ApiContext";
import { errorKind } from "../../api/errors";
import { draftQueries } from "../../api/proposed/draftQueries";
import type { Draft, DraftsApi, ReviewDecision, ReviewRequest } from "../../api/proposed/drafts";
import { worklistKeys } from "../../api/proposed/worklistQueries";
import { isDenied, isRefused } from "../../shared/QueryView";
import { emptyInput, toRequest } from "./reviewInput";

interface ReviewCommand {
  request: ReviewRequest;
  idempotencyKey: string;
}

export type Review = ReturnType<typeof useReview>;

/** The decision of one person about one draft: what they read, what they wrote and what was sent. */
export function useReview(api: DraftsApi, caseId: string, runId: string, draft: Draft | undefined) {
  const { workspaceId } = useApi();
  const client = useQueryClient();
  const [open, setOpen] = useState<ReviewDecision>();
  const [input, setInput] = useState(emptyInput);
  const [readRevision, setReadRevision] = useState<number>();
  // The first revision on screen. A later one needs a confirmation that it was read.
  if (readRevision === undefined && draft) setReadRevision(draft.draft_revision);

  const { mutate, reset, data, error, variables, isPending } = useMutation({
    // Offline, it fails at once instead of sending a decision by itself later.
    networkMode: "always",
    mutationFn: ({ request, idempotencyKey }: ReviewCommand) =>
      api.review(runId, request, idempotencyKey),
    onSuccess: async () => {
      setInput(emptyInput());
      void client.invalidateQueries({ queryKey: worklistKeys.all(workspaceId) });
      // Still pending until the draft of the server is on screen.
      await client.invalidateQueries(draftQueries.draft(api, workspaceId, caseId, runId));
      setOpen(undefined);
    },
    onError: (failure) => {
      const kind = errorKind(failure);
      if (isDenied(kind)) void client.invalidateQueries({ queryKey: [workspaceId] });
      if (kind === "conflict") {
        void client.invalidateQueries(draftQueries.draft(api, workspaceId, caseId, runId));
      }
    },
  });

  return {
    /** The decision whose dialog is open. */
    open,
    input,
    setInput,
    readRevision,
    confirmRead: () => {
      setReadRevision(draft?.draft_revision);
    },
    error,
    isPending,
    /** The confirmed decision, until the draft has another revision. */
    recorded: data?.draft_revision === draft?.draft_revision ? data : undefined,
    openDialog: (decision: ReviewDecision) => {
      const sameCommand = variables?.request.decision === decision;
      if (error && (isRefused(errorKind(error)) || !sameCommand)) reset();
      setOpen(decision);
    },
    closeDialog: () => {
      setOpen(undefined);
    },
    send: () => {
      if (!open || readRevision === undefined || isPending) return;
      const request = toRequest(open, readRevision, input);
      const unanswered =
        error &&
        !isRefused(errorKind(error)) &&
        JSON.stringify(variables.request) === JSON.stringify(request);
      mutate(unanswered ? variables : { request, idempotencyKey: crypto.randomUUID() });
    },
  };
}
