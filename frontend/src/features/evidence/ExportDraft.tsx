import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import { errorKind } from "../../api/errors";
import type { Draft, DraftsApi } from "../../api/proposed/drafts";
import { errorMessages, isDenied } from "../../shared/QueryView";
import { Button } from "../../shared/ui/Button";
import { saveFile } from "../../shared/saveFile";

/** Downloads the reviewed draft exactly as the server sends it. */
export function ExportDraft({ api, draft }: { api: DraftsApi; draft: Draft }) {
  const { workspaceId } = useApi();
  const client = useQueryClient();
  const { mutate, error, isPending } = useMutation({
    networkMode: "always",
    mutationFn: () => api.getExport(draft.run_id),
    onSuccess: (content) => {
      const name = `${draft.run_id}-revision-${String(draft.draft_revision)}.json`;
      saveFile(content, "application/json", name);
    },
    onError: (failure) => {
      if (isDenied(errorKind(failure))) {
        void client.invalidateQueries({ queryKey: [workspaceId] });
      }
    },
  });
  return (
    <>
      <Button
        aria-disabled={isPending}
        onClick={() => {
          if (!isPending) mutate();
        }}
      >
        {isPending ? "Exporting…" : "Export reviewed draft (JSON)"}
      </Button>
      {error && <p role="alert">Nothing was exported. {errorMessages[errorKind(error)]}</p>}
    </>
  );
}
