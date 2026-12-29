import type { RequirementStatus } from "../api/proposed/drafts";
import type { BadgeTone } from "./ui/Badge";

export const requirementStatuses: Record<RequirementStatus, { label: string; tone: BadgeTone }> = {
  PRESENT: { label: "Present", tone: "success" },
  MISSING: { label: "Missing", tone: "warning" },
  CONTRADICTORY: { label: "Contradictory", tone: "danger" },
  UNVERIFIED: { label: "Unverified", tone: "neutral" },
};
