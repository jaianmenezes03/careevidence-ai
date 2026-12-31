import { http, HttpResponse } from "msw";

import type { RetrievalOptions, RetrievalResult } from "../api/proposed/retrieval";
import { problem } from "./handlers";

// Hand-written and illustrative. No search ran, and the ranks say nothing about the quality of
// the real variants. Only their names are real (config/retrieval/).

type Leg = RetrievalResult["legs"][number];

const RANK_CONSTANT = 60;
const POOL_LIMIT = 50;

const passages = {
  signature: ["form", "Referral form", "v2", "Referral signed on Jan 5, 2026"],
  service: ["form", "Referral form", "v2", "Requested service: fictional imaging review"],
  service_date: ["form", "Referral form", "v2", "Service date: Jan 12, 2026"],
  note: ["note", "Intake note", "1", "The referral was discussed with the synthetic patient."],
  request: ["request", "Service request record", "1", "Request recorded on Jan 6, 2026"],
  // Without a title, as the real API answers today.
  message: ["message", null, "1", "A message asks if the referral form arrived."],
} as const;
type PassageName = keyof typeof passages;

interface FixtureQuery {
  case_id: string;
  query_id: string;
  text: string;
  /** What each leg found, best first. The hybrid variant joins both, as the backend does. */
  found: Record<Leg, PassageName[]>;
  /** The hybrid variant ran on a newer index, so it cannot be compared with the others. */
  hybridIndex?: string;
}

const queries: FixtureQuery[] = [
  {
    case_id: "case_syn_fixture_01",
    query_id: "signed-referral",
    text: "Is the referral signed?",
    found: {
      lexical: ["note", "message", "signature", "service"],
      dense: ["signature", "note", "request", "service", "service_date"],
    },
  },
  {
    case_id: "case_syn_fixture_01",
    query_id: "service-date",
    text: "What is the date of the service?",
    found: {
      lexical: ["service_date", "service"],
      dense: ["service_date", "request", "service"],
    },
    hybridIndex: "fixture-index-2",
  },
  {
    case_id: "case_syn_fixture_02",
    query_id: "prior-imaging",
    text: "Is there an earlier imaging report?",
    found: { lexical: [], dense: ["request"] },
  },
];

const variants: Record<string, Leg[]> = {
  "r0-bm25": ["lexical"],
  "r1-dense": ["dense"],
  "r2-hybrid": ["lexical", "dense"],
};

export const retrievalOptions: RetrievalOptions = {
  cases: [...new Set(queries.map((query) => query.case_id))].map((case_id) => ({
    case_id,
    queries: queries
      .filter((query) => query.case_id === case_id)
      .map(({ query_id, text }) => ({ query_id, text })),
  })),
  variants: Object.keys(variants).map((name) => ({ name })),
};

/** Reciprocal rank fusion, as in retrieval/fusion.py. One leg keeps its own order. */
function fuse(rankings: PassageName[][]): [PassageName, number][] {
  const scores = new Map<PassageName, number>();
  for (const ranking of rankings) {
    ranking.forEach((name, index) => {
      scores.set(name, (scores.get(name) ?? 0) + 1 / (RANK_CONSTANT + index + 1));
    });
  }
  return [...scores].sort(([, first], [, second]) => second - first);
}

export function findRetrievalResult(
  caseId: string | null,
  queryId: string | null,
  variant: string | null,
): RetrievalResult | undefined {
  const query = queries.find((item) => item.case_id === caseId && item.query_id === queryId);
  const legs = variants[variant ?? ""];
  if (!query || !variant || !legs) return undefined;
  return {
    inputs: {
      case_id: query.case_id,
      query_id: query.query_id,
      query_text: query.text,
      as_of: "2026-01-19T10:20:00Z",
      backend: "fixture",
      index_version: (legs.length > 1 && query.hybridIndex) || "fixture-index-1",
      splitter_version: "fixture-splitter",
      filter_version: 1,
      pool_limit: POOL_LIMIT,
    },
    variant,
    // Not a real digest: there is no file behind a fixture.
    config_sha256: String(Object.keys(variants).indexOf(variant)).repeat(64),
    legs,
    reranker_id: null,
    score_method: "rrf",
    candidates: fuse(legs.map((leg) => query.found[leg])).map(([name, score], index) => {
      const [source, title, version, quote] = passages[name];
      return {
        chunk_id: `chunk_syn_fixture_${name}`,
        rank: index + 1,
        score,
        source_id: `doc_syn_fixture_${source}`,
        source_title: title,
        source_version: version,
        quote,
      };
    }),
  };
}

export const retrievalHandlers = [
  http.get("*/v1/sandbox/retrieval", () => HttpResponse.json(retrievalOptions)),
  http.get("*/v1/sandbox/retrieval/result", ({ request }) => {
    const { searchParams: params } = new URL(request.url);
    const result = findRetrievalResult(
      params.get("case_id"),
      params.get("query_id"),
      params.get("variant"),
    );
    return result
      ? HttpResponse.json(result)
      : problem(404, "Not Found", "Retrieval result not found.");
  }),
];
