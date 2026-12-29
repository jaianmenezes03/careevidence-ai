import { useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import { caseQueries } from "../../api/queries";
import { QueryView } from "../../shared/QueryView";
import { CaseTable } from "./CaseTable";

/** Every case the real API returns, with the fields it has today. */
export function CaseList({ selectedId }: { selectedId: string | undefined }) {
  const { cases, workspaceId } = useApi();
  const list = useQuery(caseQueries.list(cases, workspaceId));
  return (
    <QueryView query={list} subject="case list">
      {({ items, count }) =>
        items.length === 0 ? (
          <p>No cases are assigned to you in this workspace.</p>
        ) : (
          <>
            <p className="mb-2 text-secondary">
              {count} {count === 1 ? "case" : "cases"} assigned to you
            </p>
            <CaseTable cases={items} selectedId={selectedId} />
          </>
        )
      }
    </QueryView>
  );
}
