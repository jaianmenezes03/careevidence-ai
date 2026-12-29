import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { WorklistApi } from "../../api/proposed/worklist";
import { worklistQueries } from "../../api/proposed/worklistQueries";
import { QueryView } from "../../shared/QueryView";
import { POLICY_PARAM, QUEUE_PARAM, readFilters, withParam } from "./filters";
import { PolicyFilter } from "./PolicyFilter";
import { QueueNavigation } from "./QueueNavigation";
import { WorklistTable } from "./WorklistTable";

interface CaseWorklistProps {
  api: WorklistApi;
  selectedId: string | undefined;
}

/** The case list with queues, status, counts and filters that the API does not provide yet. */
export function CaseWorklist({ api, selectedId }: CaseWorklistProps) {
  const { workspaceId } = useApi();
  const [params] = useSearchParams();
  const filters = readFilters(params);
  const query = useQuery(worklistQueries.list(api, workspaceId, filters));
  // After a failed refresh, old counts must not pass for current ones.
  const current = query.error ? undefined : query.data;
  const shown = current?.items.length;
  const filtered = Boolean(filters.queue ?? filters.policy_family);
  const unfiltered = withParam(withParam(params, QUEUE_PARAM), POLICY_PARAM);

  return (
    <>
      <p className="mb-4 text-secondary">
        Illustrative queues, status and counts. The API does not provide them yet.
      </p>
      <div className="mb-4 flex flex-col gap-3">
        <QueueNavigation current={filters.queue} totals={current?.totals} />
        <PolicyFilter current={filters.policy_family} families={current?.policy_families ?? []} />
      </div>
      {/* Always present, so a screen reader hears the result of a filter. */}
      <p role="status" className="mb-2 min-h-[1.5em] text-secondary">
        {shown !== undefined && `${String(shown)} ${shown === 1 ? "case" : "cases"} shown`}
      </p>
      <QueryView query={query} subject="case list">
        {({ items }) =>
          items.length > 0 ? (
            <WorklistTable cases={items} selectedId={selectedId} />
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
