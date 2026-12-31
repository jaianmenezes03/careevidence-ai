import { useParams } from "react-router";

import type { Screen } from "../../app/screens";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { CitationFacts } from "./CitationFacts";
import { CitationView } from "./CitationView";
import { EvidenceSource } from "./EvidenceSource";

/** One citation by its ID. It works without a draft, so the live build has it too. */
export function CitationScreen({ title }: Screen) {
  useDocumentTitle(title);
  const { evidenceId = "" } = useParams();
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 max-w-[640px] text-secondary">
        One citation and its source. This page does not say which case or requirement uses it.
      </p>
      <CitationView evidenceId={evidenceId} runId={null}>
        {(evidence) => (
          <div className="grid gap-8 desktop:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <section aria-labelledby="excerpt" className="min-w-0">
              <h2 id="excerpt" className="mb-3">
                Exact excerpt
              </h2>
              <CitationFacts evidence={evidence} />
            </section>
            <section aria-labelledby="source" className="min-w-0">
              <h2 id="source">Source</h2>
              <EvidenceSource evidence={evidence} runId={null} />
            </section>
          </div>
        )}
      </CitationView>
    </div>
  );
}
