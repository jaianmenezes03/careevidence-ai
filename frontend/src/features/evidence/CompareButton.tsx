import { useSearchParams } from "react-router";

import type { Requirement } from "../../api/proposed/drafts";
import { Button } from "../../shared/ui/Button";
import { compareButtonId, findComparison, withComparison } from "./selection";

/** Opens the first two citations side by side. With one citation there is nothing to compare. */
export function CompareButton({ requirement }: { requirement: Requirement }) {
  const [params, setParams] = useSearchParams();
  const [first, second] = requirement.evidence_ids;
  if (!first || !second) return null;
  return (
    <Button
      id={compareButtonId(requirement.requirement_id)}
      className="self-start"
      aria-pressed={Boolean(findComparison(params, [requirement]))}
      onClick={() => {
        setParams((current) => withComparison(current, [first, second]), {
          preventScrollReset: true,
        });
      }}
    >
      Compare sources
    </Button>
  );
}
