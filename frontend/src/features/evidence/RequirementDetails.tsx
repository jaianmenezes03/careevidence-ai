import type { DraftsApi, Requirement } from "../../api/proposed/drafts";
import { CitationCard } from "./CitationCard";
import { CompareButton } from "./CompareButton";
import { VerificationChecks } from "./VerificationChecks";

interface RequirementDetailsProps {
  api: DraftsApi;
  requirement: Requirement;
}

export function RequirementDetails({ api, requirement }: RequirementDetailsProps) {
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
              <CitationCard api={api} evidenceId={evidenceId} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-secondary">This requirement has no citation.</p>
      )}
    </div>
  );
}
