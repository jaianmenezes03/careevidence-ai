import { useSearchParams } from "react-router";

import { CITATION_PARAM } from "../../app/screens";
import { Button } from "../../shared/ui/Button";
import { CitationFacts } from "./CitationFacts";
import { CitationView } from "./CitationView";
import { citationButtonId, withCitation } from "./selection";

export function CitationCard({ evidenceId }: { evidenceId: string }) {
  const [params, setParams] = useSearchParams();
  return (
    <div className="border-l-2 border-control pl-4">
      <CitationView evidenceId={evidenceId}>
        {(evidence) => (
          <>
            <CitationFacts evidence={evidence} />
            {evidence.locator.kind === "page" && (
              <Button
                id={citationButtonId(evidenceId)}
                className="mt-3"
                aria-pressed={params.get(CITATION_PARAM) === evidenceId}
                onClick={() => {
                  setParams((current) => withCitation(current, evidenceId), {
                    preventScrollReset: true,
                  });
                }}
              >
                Show in document
              </Button>
            )}
          </>
        )}
      </CitationView>
    </div>
  );
}
