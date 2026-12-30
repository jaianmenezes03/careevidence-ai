import type { RetrievalResult } from "../../api/proposed/retrieval";
import { Timestamp } from "../../shared/ui/Timestamp";
import type { RankChange } from "./compareResults";

interface ComparisonSummaryProps {
  baseline: RetrievalResult;
  challenger: RetrievalResult;
  changes: Map<string, RankChange>;
}

/** What both variants searched, and how much the two lists have in common. */
export function ComparisonSummary({ baseline, challenger, changes }: ComparisonSummaryProps) {
  const { inputs } = baseline;
  const inBoth = [...changes.values()].filter(({ kind }) => kind !== "not-retrieved").length;
  return (
    <>
      <dl className="mb-4 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-words [&_dt]:text-secondary">
        <dt>Sources as of</dt>
        <dd>
          <Timestamp value={inputs.as_of} />
        </dd>
        <dt>Index version</dt>
        <dd>{inputs.index_version}</dd>
      </dl>
      <p role="status">
        {inBoth} in both lists, {baseline.candidates.length - inBoth} only in {baseline.variant},{" "}
        {challenger.candidates.length - inBoth} only in {challenger.variant}
      </p>
      <p className="mb-6 text-secondary">
        “Not retrieved” means that the passage is not among the {inputs.pool_limit} that a variant
        keeps at most. A score only orders its own list, so do not compare the scores of two lists.
      </p>
    </>
  );
}
