import type { AuditEvent, AuditOutcome } from "../../api/proposed/audit";
import { Badge, type BadgeTone } from "../../shared/ui/Badge";
import { LongId } from "../../shared/ui/LongId";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { Timestamp } from "../../shared/ui/Timestamp";
import { outcomeLabels } from "./auditAddress";
import { describeCode } from "./labels";

const tones: Record<AuditOutcome, BadgeTone> = {
  allowed: "success",
  denied: "danger",
  invalid: "warning",
};

/** Two columns, so a phone shows a row whole. */
export function AuditTable({ events }: { events: AuditEvent[] }) {
  return (
    <Table label="Recorded accesses" className="table-fixed">
      <thead>
        <TableRow>
          <TableHeader>Access</TableHeader>
          <TableHeader>Outcome and time</TableHeader>
        </TableRow>
      </thead>
      <tbody>
        {events.map((event) => (
          <TableRow key={event.audit_id}>
            <TableCell>
              <p className="font-medium wrap-anywhere">{describeCode(event.action)}</p>
              <p>
                <LongId>{event.resource_ref}</LongId>
              </p>
              <p className="text-secondary">
                By <LongId>{event.actor_id}</LongId>
              </p>
            </TableCell>
            <TableCell>
              <Badge tone={tones[event.outcome]}>{outcomeLabels[event.outcome]}</Badge>
              {event.reason !== null && (
                <p className="wrap-anywhere">{describeCode(event.reason)}</p>
              )}
              <p>
                <Timestamp value={event.created_at} precise />
              </p>
              <p className="text-secondary">
                Request <LongId>{event.correlation_id}</LongId>
              </p>
            </TableCell>
          </TableRow>
        ))}
      </tbody>
    </Table>
  );
}
