import type { Locator } from "../../api/proposed/recordEvidence";
import { Timestamp } from "../../shared/ui/Timestamp";

/** Where the quote is, in words. Only a page has a position that can be drawn. */
export function LocatorText({ locator }: { locator: Locator }) {
  switch (locator.kind) {
    case "page": {
      const { page, cell } = locator;
      // Rows and columns start at 0 in the API.
      const place = cell && `, row ${String(cell[0] + 1)}, column ${String(cell[1] + 1)}`;
      return (
        <>
          Page {page}
          {place}
        </>
      );
    }
    case "fhir":
      return (
        <>
          {locator.reference}, field {locator.json_pointer}
        </>
      );
    case "policy":
      return (
        <>
          {locator.policy_id}, revision {locator.revision}, section “{locator.section}”, in force
          since <Timestamp value={locator.effective_from} />
        </>
      );
  }
}
