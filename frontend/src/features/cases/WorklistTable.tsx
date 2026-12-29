import type { WorklistCase } from "../../api/proposed/worklist";
import { cn } from "../../shared/ui/cn";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { Timestamp } from "../../shared/ui/Timestamp";
import { CaseLink } from "./CaseLink";
import { RequirementSummary } from "./RequirementSummary";
import { RunStatusBadge } from "../../shared/RunStatusBadge";

// Narrow screens keep the case and its status. The details show the rest, and the documents.
const WIDE_ONLY = "hidden compact:table-cell";

interface WorklistTableProps {
  cases: WorklistCase[];
  selectedId: string | undefined;
}

export function WorklistTable({ cases, selectedId }: WorklistTableProps) {
  return (
    <Table label="Cases">
      <thead>
        <TableRow>
          <TableHeader>Case</TableHeader>
          <TableHeader className={WIDE_ONLY}>Request</TableHeader>
          <TableHeader>Status</TableHeader>
          <TableHeader className={WIDE_ONLY}>Requirements</TableHeader>
          <TableHeader className={WIDE_ONLY}>Updated</TableHeader>
        </TableRow>
      </thead>
      <tbody>
        {cases.map((item) => {
          const selected = item.case_id === selectedId;
          return (
            <TableRow key={item.case_id} className={cn(selected && "bg-sage")}>
              <TableCell className="py-1">
                <CaseLink caseId={item.case_id} selected={selected} />
              </TableCell>
              <TableCell className={WIDE_ONLY}>
                {item.service_request_ref}
                <span className="block text-secondary">{item.policy_family}</span>
              </TableCell>
              <TableCell className="whitespace-nowrap">
                <RunStatusBadge status={item.run_status} />
              </TableCell>
              <TableCell className={WIDE_ONLY}>
                <RequirementSummary counts={item.requirements} />
              </TableCell>
              <TableCell className={WIDE_ONLY}>
                <Timestamp value={item.updated_at} />
              </TableCell>
            </TableRow>
          );
        })}
      </tbody>
    </Table>
  );
}
