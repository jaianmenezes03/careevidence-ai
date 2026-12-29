import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router";

import type { DraftsApi } from "../../api/proposed/drafts";
import { Drawer } from "../../shared/ui/Drawer";
import { useMediaQuery } from "../../shared/useMediaQuery";
import { CITATION_PARAM, citationButtonId } from "./selection";
import { SourcePanel } from "./SourcePanel";

interface SourceAreaProps {
  api: DraftsApi;
  /** Evidence cited in this draft. An address with any other ID opens nothing. */
  citedIds: string[];
}

/** The source beside the checklist, or in a drawer on a narrow screen. */
export function SourceArea({ api, citedIds }: SourceAreaProps) {
  const [params, setParams] = useSearchParams();
  const requested = params.get(CITATION_PARAM);
  const evidenceId = citedIds.find((id) => id === requested);
  // Same width as the "desktop" breakpoint in tokens.css.
  const sideBySide = useMediaQuery("(min-width: 1280px)");
  const lastId = useRef(evidenceId);

  useEffect(() => {
    if (evidenceId) lastId.current = evidenceId;
  }, [evidenceId]);

  if (sideBySide) {
    return (
      <section aria-labelledby="source" className="min-w-0 border-l border-line pl-8">
        <div className="sticky top-6">
          <h2 id="source">Source</h2>
          {evidenceId ? (
            <SourcePanel api={api} evidenceId={evidenceId} />
          ) : (
            <p className="text-secondary">Choose a citation to see it in its document.</p>
          )}
        </div>
      </section>
    );
  }
  return (
    <Drawer
      open={Boolean(evidenceId)}
      onOpenChange={() => {
        setParams(
          (current) => {
            current.delete(CITATION_PARAM);
            return current;
          },
          { preventScrollReset: true },
        );
      }}
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        // From a link, the requirement of the citation may be closed.
        const button = document.getElementById(citationButtonId(lastId.current ?? ""));
        (button ?? document.getElementById("main"))?.focus();
      }}
      title="Source"
      description="The cited place is marked on the page."
    >
      {evidenceId && <SourcePanel api={api} evidenceId={evidenceId} />}
    </Drawer>
  );
}
