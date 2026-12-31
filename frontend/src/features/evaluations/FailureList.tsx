import { useRef } from "react";
import { useSearchParams } from "react-router";

import type { EvaluationFailures } from "../../api/proposed/evaluationFailures";
import { HELD_OUT_SPLIT } from "../../api/proposed/evaluationParts";
import { SidePanel } from "../../shared/SidePanel";
import { LongId } from "../../shared/ui/LongId";
import { filterFailures, readFailureFilter, RESULT_PARAM, withParam } from "./failureAddress";
import { FailureDetails } from "./FailureDetails";
import { FailureFilters } from "./FailureFilters";
import { FailureTable } from "./FailureTable";

/** The failures of one evaluation, and the chosen one beside them. */
export function FailureList({ failures }: { failures: EvaluationFailures }) {
  const { candidate_id: candidateId, split, items } = failures;
  return (
    <>
      <h2 className="break-words">
        Failures of <LongId>{candidateId}</LongId>
      </h2>
      <p className="mt-1 mb-4 text-secondary">
        Results of single cases that are not the best possible, or that have no score. Metrics of
        the whole set, such as requirements.f1_macro, have no case, so they are not here.
      </p>
      {split === HELD_OUT_SPLIT ? (
        <p>This split is locked, so nobody can see which of its cases failed.</p>
      ) : items.length === 0 ? (
        <p>No case lowered a score, and no score is missing because of an error or a skip.</p>
      ) : (
        <FailureExplorer items={items} />
      )}
    </>
  );
}

function FailureExplorer({ items }: Pick<EvaluationFailures, "items">) {
  const [params, setParams] = useSearchParams();
  const opener = useRef<HTMLElement>(null);
  const filter = readFailureFilter(params);
  const visible = filterFailures(items, filter);
  const selectedId = params.get(RESULT_PARAM);
  // Also when a filter hides it, so a link always opens what it names.
  const selected = items.find((item) => item.result_id === selectedId);
  const select = (resultId: string) => {
    setParams((current) => withParam(current, RESULT_PARAM, resultId), {
      preventScrollReset: true,
    });
  };
  return (
    <div className="grid gap-8 desktop:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <div className="min-w-0">
        <FailureFilters items={items} filter={filter} />
        <p role="status" className="mb-2 text-secondary">
          {visible.length} of {items.length} failures
        </p>
        {visible.length > 0 && (
          <FailureTable
            items={visible}
            selectedId={selectedId}
            onSelect={(resultId, button) => {
              opener.current = button;
              select(resultId);
            }}
          />
        )}
      </div>
      <SidePanel
        title="Failure"
        description="Why this result is in the list."
        emptyText="Choose a case to see why it failed."
        opener={opener}
        onClose={() => {
          select("");
        }}
      >
        {selected ? (
          <FailureDetails failure={selected} />
        ) : selectedId ? (
          <p>The failure of this address is not in this evaluation.</p>
        ) : undefined}
      </SidePanel>
    </div>
  );
}
