import type { ReactNode } from "react";

import type { EvidenceGraph, GraphNode } from "../../api/proposed/evidenceGraph";
import { DraftLink } from "../../shared/DraftLink";
import { LongId } from "../../shared/ui/LongId";
import { Timestamp } from "../../shared/ui/Timestamp";
import { RecordButton } from "./RecordButton";
import { recordName, recordType } from "./recordNames";
import { citedBy, type Relation } from "./relations";
import { RelationText } from "./RelationText";

interface RecordDetailsProps {
  node: GraphNode;
  graph: EvidenceGraph;
  /** All of them, also those that the filters hide. */
  relations: Relation[];
  onSelect: (id: string) => void;
}

export function RecordDetails({ node, graph, relations, onSelect }: RecordDetailsProps) {
  const outgoing = relations.filter(({ edge }) => edge.from === node.node_id);
  const incoming = relations.filter(({ edge }) => edge.to === node.node_id);
  return (
    <>
      <p className="text-secondary">{recordType(node)}</p>
      <h3 className="mb-3 break-words">
        <LongId>{recordName(node)}</LongId>
      </h3>
      <dl className="mb-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:wrap-anywhere [&_dt]:text-secondary">
        {node.kind === "evidence" && (
          <Field name="ID">
            <LongId>{node.evidence_id}</LongId>
          </Field>
        )}
        {node.kind === "source" && <SourceFields source={node} />}
      </dl>
      {node.kind === "requirement" && (
        <>
          {!outgoing.some(({ edge }) => edge.kind === "cites") && (
            <p className="mb-3">No citation in this draft.</p>
          )}
          <DraftLink run={graph} requirementId={node.requirement_id}>
            Open in evidence review
          </DraftLink>
        </>
      )}
      {node.kind === "evidence" &&
        citedBy(relations, node).map((requirementId) => (
          <p key={requirementId}>
            <DraftLink run={graph} requirementId={requirementId} evidenceId={node.evidence_id}>
              Open the citation of {requirementId}
            </DraftLink>
          </p>
        ))}
      <h4 className="mt-4 mb-2 font-medium">Its relations</h4>
      <ul className="flex flex-col gap-3">
        {outgoing.map(({ edge, to }) => (
          <li key={edge.edge_id}>
            This record <RelationText edge={edge} />
            <RecordButton node={to} onSelect={onSelect} />
          </li>
        ))}
        {incoming.map(({ edge, from }) => (
          <li key={edge.edge_id}>
            <RecordButton node={from} onSelect={onSelect} />
            <RelationText edge={edge} /> this record
          </li>
        ))}
      </ul>
    </>
  );
}

function Field({ name, children }: { name: string; children: ReactNode }) {
  return (
    <>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </>
  );
}

function SourceFields({ source }: { source: Extract<GraphNode, { kind: "source" }> }) {
  if (!source.in_case) {
    return (
      <>
        <Field name="Reference">{source.reference}</Field>
        <Field name="Version">Another record names it, but it is not in this case</Field>
      </>
    );
  }
  const date = (value: string | null) => (value ? <Timestamp value={value} /> : "Not stated");
  return (
    <>
      <Field name="Reference">{source.reference}</Field>
      <Field name="Version">{source.version ?? "Not stated"}</Field>
      <Field name="Recorded">{date(source.recorded_at)}</Field>
      <Field name="Effective">{date(source.effective_at)}</Field>
    </>
  );
}
