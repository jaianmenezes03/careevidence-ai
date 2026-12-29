import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router";

import type { DraftsApi, Requirement } from "../../api/proposed/drafts";
import { CITATION_PARAM } from "../../app/screens";
import { Drawer } from "../../shared/ui/Drawer";
import { useMediaQuery } from "../../shared/useMediaQuery";
import { ComparisonPanel } from "./ComparisonPanel";
import { citationButtonId, compareButtonId, findComparison, withoutSource } from "./selection";
import { SourcePanel } from "./SourcePanel";

interface SourceAreaProps {
  api: DraftsApi;
  /** An address with evidence that these do not cite opens nothing. */
  requirements: Requirement[];
}

/** One source, or two compared, beside the checklist. In a drawer on a narrow screen. */
export function SourceArea({ api, requirements }: SourceAreaProps) {
  const [params, setParams] = useSearchParams();
  const requested = params.get(CITATION_PARAM);
  const evidenceId = requirements
    .flatMap((item) => item.evidence_ids)
    .find((id) => id === requested);
  const comparison = findComparison(params, requirements);
  // Same width as the "desktop" breakpoint in tokens.css.
  const sideBySide = useMediaQuery("(min-width: 1280px)");

  const openerId = comparison
    ? compareButtonId(comparison.requirement.requirement_id)
    : evidenceId && citationButtonId(evidenceId);
  const lastOpenerId = useRef(openerId);
  useEffect(() => {
    if (openerId) lastOpenerId.current = openerId;
  }, [openerId]);

  const title = comparison ? "Compare sources" : "Source";
  const content = comparison ? (
    <ComparisonPanel api={api} comparison={comparison} />
  ) : (
    evidenceId && <SourcePanel api={api} evidenceId={evidenceId} />
  );

  if (sideBySide) {
    return (
      <section aria-labelledby="source" className="min-w-0 border-l border-line pl-8">
        <div className="sticky top-6">
          <h2 id="source" tabIndex={-1}>
            {title}
          </h2>
          {content ?? (
            <p className="text-secondary">Choose a citation to see it in its document.</p>
          )}
        </div>
      </section>
    );
  }
  return (
    <Drawer
      open={Boolean(content)}
      onOpenChange={() => {
        setParams(withoutSource, { preventScrollReset: true });
      }}
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        // From a link, the requirement of the citation may be closed.
        const button = document.getElementById(lastOpenerId.current ?? "");
        (button ?? document.getElementById("main"))?.focus();
      }}
      title={title}
      description={
        comparison
          ? "What each source says, side by side."
          : "The cited place is marked on the page."
      }
    >
      {content}
    </Drawer>
  );
}
