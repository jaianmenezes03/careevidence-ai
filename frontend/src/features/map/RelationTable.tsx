import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { useMediaQuery } from "../../shared/useMediaQuery";
import { RecordButton } from "./RecordButton";
import type { Relation } from "./relations";
import { RelationText } from "./RelationText";

interface RelationTableProps {
  relations: Relation[];
  selectedId: string | undefined;
  onSelect: (id: string, opener: HTMLElement) => void;
}

/** Every link as text, read from left to right. On a phone, the relation is above the other record. */
export function RelationTable({ relations, selectedId, onSelect }: RelationTableProps) {
  // Same width as the "compact" breakpoint in tokens.css.
  const wide = useMediaQuery("(min-width: 900px)");
  return (
    <Table label="Relations between records" className="table-fixed">
      <thead>
        <TableRow>
          <TableHeader>Record</TableHeader>
          {wide && <TableHeader>Relation</TableHeader>}
          <TableHeader>{wide ? "Other record" : "Relation and other record"}</TableHeader>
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
            {wide && (
              <TableCell>
                <RelationText edge={edge} />
              </TableCell>
            )}
            <TableCell>
              {!wide && <RelationText edge={edge} />}
              <RecordButton node={to} selected={to.node_id === selectedId} onSelect={onSelect} />
            </TableCell>
          </TableRow>
        ))}
      </tbody>
    </Table>
  );
}
