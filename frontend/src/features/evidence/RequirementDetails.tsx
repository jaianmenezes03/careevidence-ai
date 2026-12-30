import type { Requirement } from "../../api/proposed/drafts";
import { CitationCard } from "./CitationCard";
import { CompareButton } from "./CompareButton";
import { VerificationChecks } from "./VerificationChecks";

interface RequirementDetailsProps {
  runId: string;
  requirement: Requirement;
}

export function RequirementDetails({ runId, requirement }: RequirementDetailsProps) {
  const { status, evidence_ids: evidenceIds, verification } = requirement;
  return (
    <div className="flex flex-col gap-4 border-t border-line p-4">
      {status === "MISSING" && (
        <p>
          Nothing was found in the records you have access to. This does not prove that the document
          does not exist.
        </p>
      )}
      {status === "CONTRADICTORY" && (
        <p>The sources below disagree. Compare them; this page does not say which one is right.</p>
      )}
      {verification && <VerificationChecks verification={verification} />}
      <CompareButton requirement={requirement} />
      {evidenceIds.length > 0 ? (
        <ul aria-label="Citations" className="flex flex-col gap-4">
          {evidenceIds.map((evidenceId) => (
            <li key={evidenceId}>
              <CitationCard evidenceId={evidenceId} runId={runId} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-secondary">This requirement has no citation.</p>
      )}
    </div>
  );
}
