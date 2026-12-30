import { generatePath, Link } from "react-router";

import { MAP_PATH, RUN_PARAM } from "../app/screens";
import { inlineLink } from "./ui/inlineLink";

/** Opens the records of a run and their links. A run has them also before its draft. */
export function MapLink({ caseId, runId }: { caseId: string; runId: string }) {
  return (
    <Link
      to={{
        pathname: generatePath(MAP_PATH, { caseId }),
        search: new URLSearchParams({ [RUN_PARAM]: runId }).toString(),
      }}
      className={inlineLink}
    >
      Open evidence map
    </Link>
  );
}
