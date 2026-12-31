import { useInfiniteQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { Link, useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { Case } from "../../api/cases";
import { caseQueries } from "../../api/queries";
import { QueryView } from "../../shared/QueryView";
import { Button } from "../../shared/ui/Button";
import { POLICY_PARAM, QUEUE_PARAM, readFilters, withParam } from "./filters";
import { PolicyFilter } from "./PolicyFilter";
import { QueueNavigation } from "./QueueNavigation";
import { WorklistTable } from "./WorklistTable";

/** The cases of the reader, by queue and policy, one page after the other. */
export function CaseWorklist({ selectedId }: { selectedId: string | undefined }) {
  const { cases: api, workspaceId } = useApi();
  const [params] = useSearchParams();
  const status = useRef<HTMLParagraphElement>(null);
  const filters = readFilters(params);
  const query = useInfiniteQuery(caseQueries.list(api, workspaceId, filters));
  const { fetchNextPage, hasNextPage, isFetchingNextPage } = query;
  const cases = uniqueCases(query.data?.pages.flatMap(({ items }) => items) ?? []);
  // After a failed refresh, old counts must not pass for current ones.
  const current = query.error ? undefined : query.data?.pages.at(-1);
  const filtered = Boolean(filters.queue ?? filters.policy_family);
  const unfiltered = withParam(withParam(params, QUEUE_PARAM), POLICY_PARAM);

  const showMore = async () => {
    const { hasNextPage: hasMore, isError } = await fetchNextPage();
    // On the last page the button goes away, so the focus goes to the count of the list.
    if (!hasMore && !isError) status.current?.focus();
  };

  return (
    <>
      <div className="mb-4 flex flex-col gap-3">
        <QueueNavigation current={filters.queue} totals={current?.totals} />
        <PolicyFilter current={filters.policy_family} families={current?.policy_families ?? []} />
      </div>
      {/* Always present, so a screen reader hears the result of a filter. */}
      <p
        ref={status}
        role="status"
        tabIndex={-1}
        className="mb-2 min-h-[1.5em] text-secondary outline-none"
      >
        {current &&
          (hasNextPage
            ? `${String(cases.length)} of ${countCases(current.totals[filters.queue ?? "all"])} shown`
            : `${countCases(cases.length)} shown`)}
      </p>
      <QueryView query={query} subject="case list">
        {() =>
          cases.length > 0 ? (
            <>
              <WorklistTable cases={cases} selectedId={selectedId} />
              {hasNextPage && (
                <Button
                  className="mt-4"
                  aria-disabled={isFetchingNextPage}
                  onClick={() => {
                    if (!isFetchingNextPage) void showMore();
                  }}
                >
                  {isFetchingNextPage ? "Loading more cases…" : "Show more cases"}
                </Button>
              )}
            </>
          ) : filtered ? (
            <>
              <p>No case matches these filters.</p>
              <Link
                to={{ search: unfiltered.toString() }}
                className="inline-flex min-h-11 items-center text-forest underline underline-offset-4"
              >
                Clear filters
              </Link>
            </>
          ) : (
            <p>No cases are assigned to you in this workspace.</p>
          )
        }
      </QueryView>
    </>
  );
}

const countCases = (count: number) => (count === 1 ? "1 case" : `${String(count)} cases`);

/** A case that moved to another page between two requests is shown once. */
const uniqueCases = (cases: Case[]) => [
  ...new Map(cases.map((item) => [item.case_id, item])).values(),
];
