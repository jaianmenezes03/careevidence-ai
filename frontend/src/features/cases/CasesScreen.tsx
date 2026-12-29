import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import { caseQueries } from "../../api/queries";
import { QueryView } from "../../shared/QueryView";
import { Drawer } from "../../shared/ui/Drawer";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { useMediaQuery } from "../../shared/useMediaQuery";
import { CaseDetails } from "./CaseDetails";
import { CaseTable } from "./CaseTable";
import { CASE_PARAM, caseLinkId } from "./selection";

export function CasesScreen({ title }: { title: string }) {
  useDocumentTitle(title);
  const { cases, workspaceId } = useApi();
  const list = useQuery(caseQueries.list(cases, workspaceId));
  const [params, setParams] = useSearchParams();
  const selectedId = params.get(CASE_PARAM) ?? undefined;
  // Same width as the "desktop" breakpoint in tokens.css.
  const sideBySide = useMediaQuery("(min-width: 1280px)");
  const heading = useRef<HTMLHeadingElement>(null);
  const lastSelectedId = useRef(selectedId);

  useEffect(() => {
    if (selectedId) lastSelectedId.current = selectedId;
  }, [selectedId]);

  const closeDetails = () => {
    setParams(
      (current) => {
        current.delete(CASE_PARAM);
        return current;
      },
      { preventScrollReset: true },
    );
  };

  return (
    <div className="grid gap-8 desktop:grid-cols-[minmax(0,1fr)_400px]">
      <div className="min-w-0">
        <h1 ref={heading} tabIndex={-1} className="mb-4 outline-none">
          {title}
        </h1>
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
      </div>
      {sideBySide ? (
        <section aria-labelledby="case-details" className="border-l border-line pl-8">
          <h2 id="case-details">Case details</h2>
          {selectedId ? (
            <>
              <p className="mb-4 break-all text-secondary">{selectedId}</p>
              <CaseDetails key={selectedId} caseId={selectedId} />
            </>
          ) : (
            <p className="text-secondary">Select a case to see its details.</p>
          )}
        </section>
      ) : (
        <Drawer
          open={Boolean(selectedId)}
          onOpenChange={closeDetails}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            // A case opened from a link may not be in the list.
            const link = document.getElementById(caseLinkId(lastSelectedId.current ?? ""));
            (link ?? heading.current)?.focus();
          }}
          title="Case details"
          description={selectedId ?? ""}
        >
          {selectedId && <CaseDetails key={selectedId} caseId={selectedId} />}
        </Drawer>
      )}
    </div>
  );
}
