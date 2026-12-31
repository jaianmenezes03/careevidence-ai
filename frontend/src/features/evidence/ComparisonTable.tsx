import type { ReactNode } from "react";

import type { Evidence } from "../../api/proposed/recordEvidence";
import { Button } from "../../shared/ui/Button";
import { LongId } from "../../shared/ui/LongId";
import { Timestamp } from "../../shared/ui/Timestamp";
import { LocatorText } from "./LocatorText";
import { sourceName } from "./sourceName";

const date = (value: string | null) => (value ? <Timestamp value={value} /> : "Not stated");

const rows: { label: string; value: (evidence: Evidence) => ReactNode }[] = [
  { label: "Exact excerpt", value: ({ quote }) => <q>{quote}</q> },
  { label: "Place", value: ({ locator }) => <LocatorText locator={locator} /> },
  { label: "Source", value: ({ source_id: id }) => <LongId>{id}</LongId> },
  {
    label: "Version",
    value: ({ source_version: version, supersedes }) =>
      supersedes ? `${version}, replaces ${supersedes}` : version,
  },
  { label: "Effective date", value: ({ effective_at: value }) => date(value) },
  { label: "Recorded", value: ({ recorded_at: value }) => date(value) },
];

const cell = "w-1/2 px-2 pb-3 align-top break-words first:pl-0 last:pr-0";

interface ComparisonTableProps {
  sides: [Evidence, Evidence];
  onShow: (evidenceId: string) => void;
}

/** Each label has its own line, so both values stay side by side on a narrow screen. */
export function ComparisonTable({ sides, onShow }: ComparisonTableProps) {
  const [left, right] = sides;
  const hasPage = sides.some(({ locator }) => locator.kind === "page");
  return (
    <>
      <p>
        {left.source_id !== right.source_id
          ? "These are two different sources."
          : left.source_version !== right.source_version
            ? "These are two versions of the same source."
            : "Both excerpts come from the same version of one source."}
      </p>
      <table aria-label="Compared sources" className="w-full table-fixed border-collapse text-left">
        <thead>
          <tr className="border-b border-control">
            {sides.map((side) => (
              <th key={side.evidence_id} scope="col" className={cell}>
                {sourceName(side)}, version {side.source_version}
              </th>
            ))}
          </tr>
        </thead>
        {rows.map(({ label, value }) => (
          <tbody key={label} className="border-b border-line">
            <tr>
              <th
                scope="rowgroup"
                colSpan={2}
                className="pt-2 pb-1 text-[12px] font-medium text-secondary"
              >
                {label}
              </th>
            </tr>
            <tr>
              {sides.map((side) => (
                <td key={side.evidence_id} className={cell}>
                  {value(side)}
                </td>
              ))}
            </tr>
          </tbody>
        ))}
      </table>
      {hasPage && (
        <div className="grid grid-cols-2 gap-4">
          {sides.map((side) => {
            const { evidence_id: id, source_version: version, locator } = side;
            return locator.kind === "page" ? (
              <Button
                key={id}
                aria-label={`Show in document: ${sourceName(side)}, version ${version}`}
                onClick={() => {
                  onShow(id);
                }}
              >
                Show in document
              </Button>
            ) : (
              <p key={id} className="text-secondary">
                A record, not a document.
              </p>
            );
          })}
        </div>
      )}
    </>
  );
}
