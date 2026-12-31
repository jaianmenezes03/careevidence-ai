import { http, HttpResponse } from "msw";

import type { RetrievalOptions, RetrievalResult } from "../api/proposed/retrieval";
import { problem } from "./handlers";

// Hand-written and illustrative. No search ran, and the ranks say nothing about the quality of
// the real variants. The names are those of config/retrieval/, except for "fixture-rerank": no
// real variant has a reranker yet.

type Leg = RetrievalResult["legs"][number];
type Candidate = RetrievalResult["candidates"][number];

const RANK_CONSTANT = 60;
const POOL_LIMIT = 50;
/** Smaller than the real limit, so a short list also shows a passage that was left out. */
const CONTEXT_LIMIT = 4;

interface Passage {
  source: string;
  title: string | null;
  version: string;
  quote: string;
  /** A citation of drafts.ts. */
  evidenceId?: string;
  /** Too long for what is left of the context. */
  long?: boolean;
}
const form = { source: "form", title: "Referral form", version: "v2" };
const record = { title: "Service request record", version: "1" };
const passages = {
  signature: {
    ...form,
    quote: "Referral signed on Jan 5, 2026",
    evidenceId: "ev_syn_fixture_signature",
  },
  service: {
    ...form,
    quote: "Requested service: fictional imaging review",
    evidenceId: "ev_syn_fixture_form",
  },
  service_date: {
    ...form,
    quote: "Service date: Jan 12, 2026",
    evidenceId: "ev_syn_fixture_date_form",
  },
  note: {
    source: "note",
    title: "Intake note",
    version: "1",
    quote: "The referral was discussed with the synthetic patient.",
  },
  request: { ...record, source: "request", quote: "Request recorded on Jan 6, 2026" },
  // Without a title, as the real API answers today.
  message: {
    source: "message",
    title: null,
    version: "1",
    quote: "A message asks if the referral form arrived.",
    long: true,
  },
  imaging_request: { ...record, source: "02_request", quote: "Imaging review requested" },
} satisfies Record<string, Passage>;
type PassageName = keyof typeof passages;

interface FixtureQuery {
  case_id: string;
  query_id: string;
  text: string;
  /** What each leg found, best first. The hybrid variant joins both, as the backend does. */
  found: Record<Leg, PassageName[]>;
  /** The order of the reranker, best first. Without one, the reranker failed. */
  reranked?: PassageName[];
  /** The variants with two legs ran on a newer index, so they cannot be compared with the others. */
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
    reranked: ["signature", "service", "note", "request", "message", "service_date"],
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
    found: { lexical: [], dense: ["imaging_request"] },
  },
];

const variants: Record<string, { legs: Leg[]; reranker?: string }> = {
  "r0-bm25": { legs: ["lexical"] },
  "r1-dense": { legs: ["dense"] },
  "fixture-rerank": { legs: ["lexical", "dense"], reranker: "fixture-reranker" },
  // Last, because the screen starts with the first and the last one.
  "r2-hybrid": { legs: ["lexical", "dense"] },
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

const legScore: Record<Leg, (rank: number) => number> = {
  lexical: (rank) => 9 - rank * 1.3,
  dense: (rank) => 0.95 - rank * 0.07,
};
const rerankerScore = (rank: number) => 1 / (rank + 0.1);

/** Reciprocal rank fusion, as in retrieval/fusion.py. One leg keeps its own order. */
function fuse(legs: Leg[], found: FixtureQuery["found"]) {
  const pool = new Map<PassageName, { score: number; placements: Candidate["placements"] }>();
  for (const leg of legs) {
    found[leg].forEach((name, index) => {
      const rank = index + 1;
      const { score, placements } = pool.get(name) ?? { score: 0, placements: [] };
      pool.set(name, {
        score: score + 1 / (RANK_CONSTANT + rank),
        placements: [...placements, { leg, rank, score: legScore[leg](rank) }],
      });
    });
  }
  return [...pool]
    .sort(([, first], [, second]) => second.score - first.score)
    .map(([name, item], index) => ({ name, ...item, poolRank: index + 1 }));
}

/** Takes passages by rank until the context is full, as in retrieval/context.py. */
function pack(ranked: Passage[]): Candidate["context"][] {
  let taken = 0;
  return ranked.map(({ long }) => {
    if (taken >= CONTEXT_LIMIT) return "chunk_limit";
    if (long) return "token_limit";
    taken += 1;
    return "in_context";
  });
}

export function findRetrievalResult(
  caseId: string | null,
  queryId: string | null,
  variant: string | null,
): RetrievalResult | undefined {
  const query = queries.find((item) => item.case_id === caseId && item.query_id === queryId);
  const settings = variants[variant ?? ""];
  if (!query || !variant || !settings) return undefined;
  const { legs, reranker } = settings;
  const { reranked } = query;
  const pool = fuse(legs, query.found);
  const order = reranker ? reranked : undefined;
  const ranked = order
    ? pool.toSorted((first, second) => order.indexOf(first.name) - order.indexOf(second.name))
    : pool;
  const contexts = pack(ranked.map(({ name }) => passages[name]));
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
    reranker_id: reranker ?? null,
    degradation: reranker && !order ? { reason: "timeout", elapsed_ms: 812.4 } : null,
    score_method: order ? "reranker" : "rrf",
    candidates: ranked.map(({ name, score, placements, poolRank }, index) => {
      const passage: Passage = passages[name];
      const rank = index + 1;
      return {
        chunk_id: `chunk_syn_fixture_${name}`,
        rank,
        score: order ? rerankerScore(rank) : score,
        placements,
        pool_rank: poolRank,
        context: contexts[index] ?? "chunk_limit",
        evidence_id: passage.evidenceId ?? null,
        source_id: `doc_syn_fixture_${passage.source}`,
        source_title: passage.title,
        source_version: passage.version,
        quote: passage.quote,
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
