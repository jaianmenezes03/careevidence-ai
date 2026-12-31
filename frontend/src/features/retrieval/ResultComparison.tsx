import type { RetrievalCandidate, RetrievalResult } from "../../api/proposed/retrieval";
import { Timestamp } from "../../shared/ui/Timestamp";
import { compareRanks, findDifferences, type RankChange } from "./compareResults";
import { InputDifferences } from "./InputDifferences";
import { RankChangeText } from "./RankChangeText";
import { RankedList } from "./RankedList";

interface ResultComparisonProps {
  baseline: RetrievalResult;
  challenger: RetrievalResult;
}

export function ResultComparison({ baseline, challenger }: ResultComparisonProps) {
  const differences = findDifferences(baseline.inputs, challenger.inputs);
  const lists = "grid gap-8 desktop:grid-cols-2";
  if (differences.length > 0) {
    return (
      <>
        <InputDifferences
          differences={differences}
          baseline={baseline.variant}
          challenger={challenger.variant}
        />
        <div className={lists}>
          <RankedList side="Baseline" result={baseline} />
          <RankedList side="Challenger" result={challenger} />
        </div>
      </>
    );
  }

  const { inputs } = baseline;
  const changes = compareRanks(baseline, challenger);
  const inBoth = [...changes.values()].filter(({ kind }) => kind !== "not-retrieved").length;
  const noteFor =
    (other: RetrievalResult, shown: (change: RankChange) => boolean) =>
    ({ chunk_id: id }: RetrievalCandidate) => {
      const change = changes.get(id);
      return change && shown(change) && <RankChangeText change={change} other={other.variant} />;
    };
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
      <div className={lists}>
        <RankedList
          side="Baseline"
          result={baseline}
          // The list of the challenger says how far a passage moved.
          note={noteFor(challenger, ({ kind }) => kind === "not-retrieved")}
        />
        <RankedList side="Challenger" result={challenger} note={noteFor(baseline, () => true)} />
      </div>
    </>
  );
}
