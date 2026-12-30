import { useRef } from "react";
import { useSearchParams } from "react-router";

import type { RetrievalCandidate, RetrievalResult } from "../../api/proposed/retrieval";
import { PASSAGE_PARAM } from "./choice";
import { compareRanks, findDifferences, type RankChange } from "./compareResults";
import { ComparisonSummary } from "./ComparisonSummary";
import { InputDifferences } from "./InputDifferences";
import { PassageDetails } from "./PassageDetails";
import { PassagePanel } from "./PassagePanel";
import { RankChangeText } from "./RankChangeText";
import { RankedList } from "./RankedList";

interface ResultComparisonProps {
  baseline: RetrievalResult;
  challenger: RetrievalResult;
}

/** Two lists and one chosen passage. Different inputs take the changes of rank away. */
export function ResultComparison({ baseline, challenger }: ResultComparisonProps) {
  const [params, setParams] = useSearchParams();
  const opener = useRef<HTMLElement>(null);
  const selectedId = params.get(PASSAGE_PARAM);
  const differences = findDifferences(baseline.inputs, challenger.inputs);
  const comparable = differences.length === 0;
  const changes = comparable ? compareRanks(baseline, challenger) : new Map<string, RankChange>();

  const noteFor =
    (other: RetrievalResult, shown: (change: RankChange) => boolean) =>
    ({ chunk_id: id }: RetrievalCandidate) => {
      const change = changes.get(id);
      return change && shown(change) && <RankChangeText change={change} other={other.variant} />;
    };
  const select = (id: string | null) => {
    setParams(
      (current) => {
        if (id === null) current.delete(PASSAGE_PARAM);
        else current.set(PASSAGE_PARAM, id);
        return current;
      },
      { preventScrollReset: true },
    );
  };
  const listProps = {
    selectedId,
    onSelect: (id: string, button: HTMLElement) => {
      opener.current = button;
      select(id);
    },
  };
  return (
    <>
      {comparable ? (
        <ComparisonSummary baseline={baseline} challenger={challenger} changes={changes} />
      ) : (
        <InputDifferences
          differences={differences}
          baseline={baseline.variant}
          challenger={challenger.variant}
        />
      )}
      <div className="grid gap-8 desktop:grid-cols-3 desktop:gap-6">
        <RankedList
          {...listProps}
          side="Baseline"
          result={baseline}
          // The list of the challenger says how far a passage moved.
          note={noteFor(challenger, ({ kind }) => kind === "not-retrieved")}
        />
        <RankedList
          {...listProps}
          side="Challenger"
          result={challenger}
          note={noteFor(baseline, () => true)}
        />
        <PassagePanel
          opener={opener}
          onClose={() => {
            select(null);
          }}
        >
          {selectedId === null ? undefined : (
            <PassageDetails
              chunkId={selectedId}
              results={[baseline, challenger]}
              comparable={comparable}
            />
          )}
        </PassagePanel>
      </div>
    </>
  );
}
