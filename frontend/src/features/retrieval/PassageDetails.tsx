import { generatePath, Link } from "react-router";

import type { RetrievalResult } from "../../api/proposed/retrieval";
import { CITATION_PATH } from "../../app/screens";
import { inlineLink } from "../../shared/ui/inlineLink";
import { LongId } from "../../shared/ui/LongId";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { type StageName, stageNames, readStages } from "./stages";
import { StageOutcomeText } from "./StageOutcomeText";

const stageLabels: Record<StageName, string> = {
  lexical: "Lexical search",
  dense: "Dense search",
  fusion: "Fusion",
  reranker: "Reranker",
  context: "Context",
};

interface PassageDetailsProps {
  chunkId: string;
  results: [baseline: RetrievalResult, challenger: RetrievalResult];
  /** False when the two did not search the same thing. */
  comparable: boolean;
}

/** One passage: where it comes from, and what each stage of the two variants did with it. */
export function PassageDetails({ chunkId, results, comparable }: PassageDetailsProps) {
  const passage = results
    .flatMap((result) => result.candidates)
    .find((item) => item.chunk_id === chunkId);
  if (!passage) return <p>Neither of the two variants retrieved the passage of this address.</p>;
  const columns = results.map((result) => ({
    variant: result.variant,
    stages: readStages(result, chunkId),
  }));
  return (
    <>
      <p className="font-medium break-words">
        <LongId>{passage.source_title ?? passage.source_id}</LongId>
      </p>
      <blockquote className="my-2 break-words">“{passage.quote}”</blockquote>
      <dl className="mb-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1 text-secondary [&_dd]:wrap-anywhere">
        <dt>Source</dt>
        <dd>
          <LongId>{passage.source_id}</LongId>, version {passage.source_version}
        </dd>
        <dt>Passage</dt>
        <dd>
          <LongId>{passage.chunk_id}</LongId>
        </dd>
      </dl>
      <p className="mb-4">
        {passage.evidence_id ? (
          <Link
            to={generatePath(CITATION_PATH, { evidenceId: passage.evidence_id })}
            className={inlineLink}
          >
            Open the source at this passage
          </Link>
        ) : (
          "This passage has no citation to open."
        )}
      </p>
      {!comparable && (
        <p className="mb-3">
          The two variants did not search the same thing, so do not compare their ranks.
        </p>
      )}
      <Table label="Stages of this passage" className="table-fixed">
        <thead>
          <TableRow>
            <TableHeader className="w-24">Stage</TableHeader>
            {columns.map(({ variant }) => (
              <TableHeader key={variant} className="break-words">
                {variant}
              </TableHeader>
            ))}
          </TableRow>
        </thead>
        <tbody>
          {stageNames.map((stage) => (
            <TableRow key={stage}>
              <TableHeader scope="row" className="align-top">
                {stageLabels[stage]}
              </TableHeader>
              {columns.map(({ variant, stages }) => (
                <TableCell key={variant} className="break-words">
                  <StageOutcomeText outcome={stages[stage]} />
                </TableCell>
              ))}
            </TableRow>
          ))}
        </tbody>
      </Table>
      <p className="mt-3 text-secondary">
        Each stage has its own kind of score, so do not compare the scores of two stages.
      </p>
    </>
  );
}
