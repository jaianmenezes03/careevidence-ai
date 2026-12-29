import type { Verification } from "../../api/proposed/drafts";
import { Badge } from "../../shared/ui/Badge";

const checks: { key: keyof Verification; label: string }[] = [
  { key: "locator_valid", label: "Text found at the cited place" },
  { key: "scope_valid", label: "Source belongs to this case" },
  { key: "applicability_valid", label: "Applies on the request date" },
  { key: "supported", label: "Supports the requirement" },
];

function Result({ value }: { value: boolean | null }) {
  if (value === null) return <Badge>Not checked</Badge>;
  return value ? <Badge tone="success">Yes</Badge> : <Badge tone="danger">No</Badge>;
}

/** Shown apart, because a citation in the right place may still not support the requirement. */
export function VerificationChecks({ verification }: { verification: Verification }) {
  return (
    <dl className="grid grid-cols-[minmax(0,auto)_auto] justify-start gap-x-6 gap-y-2 [&_dt]:text-secondary">
      {checks.map(({ key, label }) => (
        <div key={key} className="contents">
          <dt>{label}</dt>
          <dd>
            <Result value={verification[key]} />
          </dd>
        </div>
      ))}
    </dl>
  );
}
