import { Link } from "react-router";

import type { Case } from "../../api/cases";
import { cn } from "../../shared/ui/cn";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { Timestamp } from "../../shared/ui/Timestamp";
import { CASE_PARAM, caseLinkId } from "./selection";

// Narrow screens keep only what identifies the case; the details show the rest.
const WIDE_ONLY = "hidden compact:table-cell";

interface CaseTableProps {
  cases: Case[];
  selectedId: string | undefined;
}

export function CaseTable({ cases, selectedId }: CaseTableProps) {
  return (
    <Table label="Cases">
      <thead>
        <TableRow>
          <TableHeader>Case</TableHeader>
          <TableHeader>Request</TableHeader>
          <TableHeader className={WIDE_ONLY}>Patient</TableHeader>
          <TableHeader className={WIDE_ONLY}>Created</TableHeader>
        </TableRow>
      </thead>
      <tbody>
        {cases.map((item) => {
          const selected = item.case_id === selectedId;
          return (
            <TableRow key={item.case_id} className={cn(selected && "bg-sage")}>
              <TableCell className="py-1">
                <Link
                  id={caseLinkId(item.case_id)}
                  to={{ search: new URLSearchParams({ [CASE_PARAM]: item.case_id }).toString() }}
                  preventScrollReset
                  {...(selected && { "aria-current": "true" as const })}
                  className="inline-flex min-h-11 items-center font-medium text-forest underline underline-offset-4"
                >
                  {item.case_id}
                </Link>
              </TableCell>
              <TableCell>
                {item.service_request_ref}
                <span className="block text-secondary">{item.policy_family}</span>
              </TableCell>
              <TableCell className={WIDE_ONLY}>{item.patient_id}</TableCell>
              <TableCell className={cn(WIDE_ONLY, "whitespace-nowrap")}>
                <Timestamp value={item.created_at} />
              </TableCell>
            </TableRow>
          );
        })}
      </tbody>
    </Table>
  );
}
