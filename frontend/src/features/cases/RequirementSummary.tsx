import type { RequirementCounts } from "../../api/proposed/worklist";
import { openRequirements, presentOfTotal } from "./requirements";

export function RequirementSummary({ counts }: { counts: RequirementCounts | null }) {
  if (!counts) return <span className="text-secondary">Not checked yet</span>;
  const open = openRequirements(counts);
  return (
    <>
      {presentOfTotal(counts)}
      {open && <span className="block text-secondary">{open}</span>}
    </>
  );
}
