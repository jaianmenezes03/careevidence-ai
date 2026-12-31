import type { ReactNode } from "react";

import type { RetrievalCandidate, RetrievalResult } from "../../api/proposed/retrieval";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";

const legLabels: Record<RetrievalResult["legs"][number], string> = {
  lexical: "lexical search",
  dense: "dense search",
};
const scoreLabels: Record<RetrievalResult["score_method"], string> = {
  rrf: "Fusion score (RRF)",
  reranker: "Reranker score",
};

interface RankedListProps {
  side: "Baseline" | "Challenger";
  result: RetrievalResult;
  /** What the other list says about a passage. Left out when the two cannot be compared. */
  note?: (candidate: RetrievalCandidate) => ReactNode;
}

/** The passages of one variant, in the order of the server. */
export function RankedList({ side, result, note }: RankedListProps) {
  const { variant, legs, reranker_id: reranker, candidates, config_sha256: hash } = result;
  const title = `${side}: ${variant}`;
  return (
    <section aria-label={title} className="min-w-0">
      <h2>{title}</h2>
      <p className="text-secondary">
        Uses {legs.map((leg) => legLabels[leg]).join(" and ")},{" "}
        {reranker ? `with the reranker ${reranker}` : "without a reranker"}.
      </p>
      <p className="mb-3 break-all text-secondary">Configuration {hash.slice(0, 12)}</p>
      {candidates.length === 0 ? (
        <p>This variant retrieved no passage.</p>
      ) : (
        <Table label={`Passages of ${variant}`} className="table-fixed">
          <thead>
            <TableRow>
              <TableHeader className="w-28">Rank</TableHeader>
              <TableHeader>Passage</TableHeader>
            </TableRow>
          </thead>
          <tbody>
            {candidates.map((candidate) => (
              <TableRow key={candidate.chunk_id}>
                <TableCell>
                  <p className="font-medium">{candidate.rank}</p>
                  {note && <p className="text-secondary">{note(candidate)}</p>}
                </TableCell>
                <TableCell>
                  <p className="break-words font-medium">
                    {candidate.source_title ?? candidate.source_id}, version{" "}
                    {candidate.source_version}
                  </p>
                  <p className="break-words">“{candidate.quote}”</p>
                  <p className="text-secondary">
                    {scoreLabels[result.score_method]}:{" "}
                    {candidate.score === null ? "not recorded" : candidate.score.toFixed(4)}
                  </p>
                </TableCell>
              </TableRow>
            ))}
          </tbody>
        </Table>
      )}
    </section>
  );
}
