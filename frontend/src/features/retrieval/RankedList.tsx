import type { ReactNode } from "react";

import type { RetrievalCandidate, RetrievalResult } from "../../api/proposed/retrieval";
import { Badge } from "../../shared/ui/Badge";
import { LongId } from "../../shared/ui/LongId";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { failureText } from "./failureText";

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
  /** What the other list says about a passage. Empty when the two cannot be compared. */
  note: (candidate: RetrievalCandidate) => ReactNode;
  selectedId: string | null;
  onSelect: (chunkId: string, opener: HTMLElement) => void;
}

/** The passages of one variant, in the order of the server. */
export function RankedList({ side, result, note, selectedId, onSelect }: RankedListProps) {
  const { variant, legs, reranker_id: reranker, degradation, candidates } = result;
  const inContext = candidates.filter((item) => item.context === "in_context").length;
  const title = `${side}: ${variant}`;
  return (
    <section aria-label={title} className="min-w-0">
      <h2>{title}</h2>
      <p className="text-secondary">
        Uses {legs.map((leg) => legLabels[leg]).join(" and ")},{" "}
        {reranker ? `with the reranker ${reranker}` : "without a reranker"}.
      </p>
      <p className="mb-3 break-all text-secondary">
        Configuration {result.config_sha256.slice(0, 12)}
      </p>
      {degradation && (
        <div className="mb-3 flex flex-col items-start gap-1">
          <Badge tone="warning">Reranker failed</Badge>
          <p>
            The reranker failed: {failureText(degradation.reason, degradation.elapsed_ms)}. This
            list keeps the order of the fusion.
          </p>
        </div>
      )}
      {candidates.length > 0 && (
        <p className="mb-2">
          {inContext} of {candidates.length} passages went into the context
        </p>
      )}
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
                  <p className="text-secondary">{note(candidate)}</p>
                </TableCell>
                <TableCell>
                  <button
                    type="button"
                    // Passages of one source have the same name, so the quote tells them apart.
                    aria-describedby={`${side}-${candidate.chunk_id}`}
                    aria-pressed={candidate.chunk_id === selectedId}
                    onClick={(event) => {
                      onSelect(candidate.chunk_id, event.currentTarget);
                    }}
                    className="min-h-6 max-w-full rounded-sm text-left wrap-anywhere text-forest underline underline-offset-4 aria-pressed:bg-sage pointer-coarse:min-h-11"
                  >
                    <LongId>{candidate.source_title ?? candidate.source_id}</LongId>, version{" "}
                    {candidate.source_version}
                  </button>
                  <p id={`${side}-${candidate.chunk_id}`} className="break-words">
                    “{candidate.quote}”
                  </p>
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
