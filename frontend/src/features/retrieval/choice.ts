import type { RetrievalOptions } from "../../api/proposed/retrieval";
import { CASE_PARAM } from "../../app/screens";

// The choice lives in the address, so a link opens the same comparison. It has only IDs of the
// closed list, never the text of a query.
export const QUERY_PARAM = "query";
export const BASELINE_PARAM = "baseline";
export const CHALLENGER_PARAM = "challenger";
/** The passage whose stages are shown. */
export const PASSAGE_PARAM = "passage";

export interface Choice {
  caseId: string;
  queryId: string;
  baseline: string;
  challenger: string;
}

/**
 * Starts with the first case and query, and with the first and the last variant. A value of the
 * address that is not in the list stays as it is, so the screen never shows another comparison
 * than the one of the link.
 */
export function readChoice(params: URLSearchParams, options: RetrievalOptions): Choice {
  const caseId = params.get(CASE_PARAM) ?? options.cases[0]?.case_id ?? "";
  const queries = options.cases.find((item) => item.case_id === caseId)?.queries ?? [];
  return {
    caseId,
    queryId: params.get(QUERY_PARAM) ?? queries[0]?.query_id ?? "",
    baseline: params.get(BASELINE_PARAM) ?? options.variants[0]?.name ?? "",
    challenger: params.get(CHALLENGER_PARAM) ?? options.variants.at(-1)?.name ?? "",
  };
}

/** Why the choice cannot be compared, or undefined. */
export function findProblem(choice: Choice, options: RetrievalOptions): string | undefined {
  const { caseId, queryId, baseline, challenger } = choice;
  const isVariant = (name: string) => options.variants.some((item) => item.name === name);
  const known = options.cases
    .find((item) => item.case_id === caseId)
    ?.queries.some((item) => item.query_id === queryId);
  if (!known || !isVariant(baseline) || !isVariant(challenger)) {
    return "This address has a case, query or variant that is not in the list. Choose another one.";
  }
  return baseline === challenger ? "Choose two different variants to compare them." : undefined;
}

export function withChoice(params: URLSearchParams, name: string, value: string): URLSearchParams {
  params.set(name, value);
  // Each case has its own queries, and another search finds other passages.
  if (name === CASE_PARAM) params.delete(QUERY_PARAM);
  if (name === CASE_PARAM || name === QUERY_PARAM) params.delete(PASSAGE_PARAM);
  return params;
}
