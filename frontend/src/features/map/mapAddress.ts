import { requirementStatusSchema } from "../../api/proposed/drafts";
import type { EdgeKind } from "../../api/proposed/evidenceGraph";
import { relationLabels, type RelationFilter } from "./relations";

// The filters and the chosen record live in the address, so a link shows the same thing.
export const RELATION_PARAM = "relation";
export const STATUS_PARAM = "status";
export const RECORD_PARAM = "record";
export const VIEW_PARAM = "view";

export type MapView = "graph" | "table";

/** Undefined when the address does not choose, so the width of the screen does. */
export function readView(params: URLSearchParams): MapView | undefined {
  const view = params.get(VIEW_PARAM);
  return view === "graph" || view === "table" ? view : undefined;
}

/** A value in the address that does not exist filters nothing. */
export function readFilter(params: URLSearchParams): RelationFilter {
  const kind = params.get(RELATION_PARAM);
  return {
    kind: (Object.keys(relationLabels) as EdgeKind[]).find((item) => item === kind),
    status: requirementStatusSchema.options.find((item) => item === params.get(STATUS_PARAM)),
  };
}

export function withValue(params: URLSearchParams, name: string, value: string): URLSearchParams {
  if (value) params.set(name, value);
  else params.delete(name);
  return params;
}
