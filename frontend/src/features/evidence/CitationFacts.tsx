import type { Evidence } from "../../api/proposed/recordEvidence";
import { LongId } from "../../shared/ui/LongId";
import { Timestamp } from "../../shared/ui/Timestamp";
import { LocatorText } from "./LocatorText";
import { sourceName } from "./sourceName";

/** The exact quote, and what identifies its source. */
export function CitationFacts({ evidence }: { evidence: Evidence }) {
  return (
    <>
      <p className="font-medium break-words">{sourceName(evidence)}</p>
      <blockquote className="my-2 break-words">“{evidence.quote}”</blockquote>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1 text-secondary [&_dd]:break-words">
        <dt>Place</dt>
        <dd>
          <LocatorText locator={evidence.locator} />
        </dd>
        <dt>Source</dt>
        <dd>
          <LongId>{evidence.source_id}</LongId>, version {evidence.source_version}
        </dd>
        <dt>SHA-256</dt>
        <dd>{evidence.source_sha256}</dd>
        <dt>Recorded</dt>
        <dd>{evidence.recorded_at ? <Timestamp value={evidence.recorded_at} /> : "Not stated"}</dd>
      </dl>
    </>
  );
}
