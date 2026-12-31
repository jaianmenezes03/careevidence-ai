import type { CostBasis, UsageComponent } from "../../api/proposed/usage";

export const componentNames: Record<UsageComponent, string> = {
  planner: "Planner",
  embedding: "Embedding",
  reranker: "Reranker",
  generator: "Generator",
  verifier: "Verifier",
};

export const basisLabels: Record<CostBasis, { label: string; bar: string }> = {
  actual: { label: "Actual", bar: "bg-success" },
  estimated: { label: "Estimated", bar: "border-2 border-dashed border-info bg-info-bg" },
  local: { label: "Local share", bar: "bg-secondary" },
};
