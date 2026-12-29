import type { Requirement, RequirementStatus } from "../../api/proposed/drafts";
import type { BadgeTone } from "../../shared/ui/Badge";

export const requirementStatuses: Record<RequirementStatus, { label: string; tone: BadgeTone }> = {
  PRESENT: { label: "Present", tone: "success" },
  MISSING: { label: "Missing", tone: "warning" },
  CONTRADICTORY: { label: "Contradictory", tone: "danger" },
  UNVERIFIED: { label: "Unverified", tone: "neutral" },
};

/** "4 of 6 present, 1 missing, 1 contradictory": a count always comes with its total. */
export function countByStatus(requirements: Requirement[]): string {
  const count = (status: RequirementStatus) =>
    requirements.filter((requirement) => requirement.status === status).length;
  const open = (["MISSING", "CONTRADICTORY", "UNVERIFIED"] as const)
    .filter((status) => count(status) > 0)
    .map((status) => `${String(count(status))} ${status.toLowerCase()}`);
  return [`${String(count("PRESENT"))} of ${String(requirements.length)} present`, ...open].join(
    ", ",
  );
}
