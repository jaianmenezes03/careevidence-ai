import type { Requirement } from "../../api/proposed/drafts";
import { CITATION_PARAM } from "../../app/screens";

// What the source area shows lives in the address, so a link shows the same thing. It is either
// one citation or two citations of one requirement.
const COMPARE_PARAM = "compare";

export const citationButtonId = (evidenceId: string) => `citation-${evidenceId}`;
export const compareButtonId = (requirementId: string) => `compare-${requirementId}`;

export function withoutSource(params: URLSearchParams): URLSearchParams {
  params.delete(CITATION_PARAM);
  params.delete(COMPARE_PARAM);
  return params;
}

export function withCitation(params: URLSearchParams, evidenceId: string): URLSearchParams {
  withoutSource(params).set(CITATION_PARAM, evidenceId);
  return params;
}

export function withComparison(params: URLSearchParams, pair: EvidencePair): URLSearchParams {
  withoutSource(params);
  for (const evidenceId of pair) params.append(COMPARE_PARAM, evidenceId);
  return params;
}

export type EvidencePair = readonly [first: string, second: string];

export interface Comparison {
  requirement: Requirement;
  pair: EvidencePair;
}

/** Undefined unless one requirement of this draft cites both sides. */
export function findComparison(
  params: URLSearchParams,
  requirements: Requirement[],
): Comparison | undefined {
  const [first, second, ...others] = params.getAll(COMPARE_PARAM);
  if (!first || !second || first === second || others.length > 0) return undefined;
  const requirement = requirements.find(
    ({ evidence_ids: ids }) => ids.includes(first) && ids.includes(second),
  );
  return requirement && { requirement, pair: [first, second] };
}
