import type { GraphNode } from "../../api/proposed/evidenceGraph";

const sourceTypes = { document: "Document", fhir: "FHIR record", policy: "Policy" };

export function recordType(node: GraphNode): string {
  switch (node.kind) {
    case "request":
      return "Request";
    case "requirement":
      return "Requirement";
    case "evidence":
      return "Citation";
    case "source":
      return sourceTypes[node.source_type];
  }
}

export function recordName(node: GraphNode): string {
  switch (node.kind) {
    case "request":
      return node.reference;
    case "requirement":
      return node.requirement_id;
    case "evidence":
      return `“${node.quote}”`;
    case "source": {
      const name = node.title ?? node.reference;
      return node.version === null ? name : `${name}, version ${node.version}`;
    }
  }
}
