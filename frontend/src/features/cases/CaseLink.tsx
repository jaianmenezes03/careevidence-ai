import { Link, useSearchParams } from "react-router";

import { CASE_PARAM } from "../../app/screens";
import { LongId } from "../../shared/ui/LongId";
import { caseLinkId } from "./selection";

/** Opens the details of a case and keeps the filters in the address. */
export function CaseLink({ caseId, selected }: { caseId: string; selected: boolean }) {
  const [params] = useSearchParams();
  const search = new URLSearchParams(params);
  search.set(CASE_PARAM, caseId);
  return (
    <Link
      id={caseLinkId(caseId)}
      to={{ search: search.toString() }}
      preventScrollReset
      {...(selected && { "aria-current": "true" as const })}
      className="inline-flex min-h-11 items-center font-medium text-forest underline underline-offset-4"
    >
      <LongId>{caseId}</LongId>
    </Link>
  );
}
