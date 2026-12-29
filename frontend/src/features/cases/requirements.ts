import type { RequirementCounts } from "../../api/proposed/worklist";

/** "4 of 6 present": a count always comes with its total. */
export function presentOfTotal(counts: RequirementCounts): string {
  const total = counts.present + counts.missing + counts.contradictory + counts.unverified;
  return `${String(counts.present)} of ${String(total)} present`;
}

/** "1 missing, 1 contradictory", or an empty text when every requirement is present. */
export function openRequirements(counts: RequirementCounts): string {
  return (["missing", "contradictory", "unverified"] as const)
    .filter((status) => counts[status] > 0)
    .map((status) => `${String(counts[status])} ${status}`)
    .join(", ");
}
