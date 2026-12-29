import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { RecordButton } from "./RecordButton";
import type { Relation } from "./relations";
import { RelationText } from "./RelationText";

interface RelationTableProps {
  relations: Relation[];
  selectedId: string | undefined;
  onSelect: (id: string, opener: HTMLElement) => void;
}

/** Every link as text, read from left to right. */
export function RelationTable({ relations, selectedId, onSelect }: RelationTableProps) {
  return (
    <Table label="Relations between records" className="min-w-[560px] table-fixed">
      <thead>
        <TableRow>
          <TableHeader>Record</TableHeader>
          <TableHeader>Relation</TableHeader>
          <TableHeader>Other record</TableHeader>
        </TableRow>
      </thead>
      <tbody>
        {relations.map(({ edge, from, to }) => (
          <TableRow key={edge.edge_id}>
            <TableCell>
              <RecordButton
                node={from}
                selected={from.node_id === selectedId}
                onSelect={onSelect}
              />
            </TableCell>
            <TableCell>
              <RelationText edge={edge} />
            </TableCell>
            <TableCell>
              <RecordButton node={to} selected={to.node_id === selectedId} onSelect={onSelect} />
            </TableCell>
          </TableRow>
        ))}
      </tbody>
    </Table>
  );
}
