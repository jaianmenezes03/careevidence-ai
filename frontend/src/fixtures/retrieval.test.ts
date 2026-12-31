import { expect, it } from "vitest";

import { allEvidence } from "./drafts";
import { findRetrievalResult, retrievalOptions } from "./retrieval";

it("links each passage only to a citation of its own source version", () => {
  const candidates = retrievalOptions.cases.flatMap(({ case_id, queries }) =>
    queries.flatMap(({ query_id }) =>
      retrievalOptions.variants.flatMap(
        ({ name }) => findRetrievalResult(case_id, query_id, name)?.candidates ?? [],
      ),
    ),
  );
  const cited = candidates.filter((item) => item.evidence_id !== null);
  expect(cited.length).toBeGreaterThan(0);
  for (const passage of cited) {
    const evidence = allEvidence.find((item) => item.evidence_id === passage.evidence_id);
    expect(evidence).toMatchObject({
      source_id: passage.source_id,
      source_version: passage.source_version,
    });
    expect(passage.quote).toContain(evidence?.quote);
  }
});
