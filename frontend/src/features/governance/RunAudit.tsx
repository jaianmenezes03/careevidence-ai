import { useInfiniteQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { AuditEvent } from "../../api/audit";
import { QueryView } from "../../shared/QueryView";
import { Button } from "../../shared/ui/Button";
import { readAuditFilter } from "./auditAddress";
import { AuditFilters } from "./AuditFilters";
import { AuditTable } from "./AuditTable";

/** The accesses recorded for one run. There is no list of the whole workspace. */
export function RunAudit({ runId }: { runId: string }) {
  const { audit: api, workspaceId } = useApi();
  const heading = useRef<HTMLHeadingElement>(null);
  const [params] = useSearchParams();
  const filter = readAuditFilter(params);
  const isFiltered = filter.action !== undefined || filter.outcome !== undefined;
  const query = useInfiniteQuery({
    queryKey: [workspaceId, "run-audit", runId, filter],
    queryFn: ({ pageParam, signal }) => api.list(runId, filter, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_after,
    // The server records each reading of this list, so only a person asks for it again. Lost
    // access still hides it, because the permissions around it are read again.
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const { fetchNextPage, hasNextPage, isFetchingNextPage } = query;
  const events = uniqueEvents(query.data?.pages.flatMap(({ items }) => items) ?? []);

  const showOlder = async () => {
    const { hasNextPage: hasMore, isError } = await fetchNextPage();
    // On the last page the button goes away, so the focus goes to the top of its list.
    if (!hasMore && !isError) heading.current?.focus();
  };

  return (
    <section aria-labelledby="audit" className="mt-8">
      <h2 id="audit" ref={heading} tabIndex={-1} className="outline-none">
        Audit of the run
      </h2>
      <p className="text-secondary">
        Each access that the server recorded, allowed or not. It has only IDs, never the text that
        was read.
      </p>
      <AuditFilters filter={filter} actions={events.map(({ action }) => action)} />
      <QueryView query={query} subject="audit of the run">
        {() => (
          <>
            {events.length === 0 ? (
              <p role="status">
                {isFiltered
                  ? "No recorded access fits these filters."
                  : "No access is recorded for this run. That does not prove that nobody read it."}
              </p>
            ) : (
              <>
                <p role="status" className="mb-2">
                  {countEvents(events.length)}, the newest first.{" "}
                  {hasNextPage ? "There are older ones that are not shown." : "There are no more."}
                </p>
                <AuditTable events={events} />
              </>
            )}
            {hasNextPage && (
              <Button
                className="mt-4"
                aria-disabled={isFetchingNextPage}
                onClick={() => {
                  if (!isFetchingNextPage) void showOlder();
                }}
              >
                {isFetchingNextPage ? "Loading older accesses…" : "Show older accesses"}
              </Button>
            )}
          </>
        )}
      </QueryView>
    </section>
  );
}

const countEvents = (count: number) => (count === 1 ? "1 access" : `${String(count)} accesses`);

/** An event that moved to another page between two requests is shown once. */
const uniqueEvents = (events: AuditEvent[]) => [
  ...new Map(events.map((event) => [event.audit_id, event])).values(),
];
