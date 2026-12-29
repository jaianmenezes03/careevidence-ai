import type { RunStatus } from "../../api/proposed/worklist";
import { Badge, type BadgeTone } from "../../shared/ui/Badge";

const statuses: Record<RunStatus, { label: string; tone: BadgeTone }> = {
  QUEUED: { label: "Queued", tone: "info" },
  RUNNING: { label: "Running", tone: "info" },
  AWAITING_REVIEW: { label: "Awaiting review", tone: "warning" },
  FINALIZED: { label: "Finalized", tone: "success" },
  REJECTED: { label: "Rejected", tone: "danger" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
  FAILED: { label: "Failed", tone: "danger" },
};

/** Status of the latest run of a case. */
export function RunStatusBadge({ status }: { status: RunStatus | null }) {
  if (!status) return <Badge>No run yet</Badge>;
  const { label, tone } = statuses[status];
  return <Badge tone={tone}>{label}</Badge>;
}
