import type { Evidence } from "../../api/evidence";

/** The API has no title for most sources yet, so their ID is the name. */
export const sourceName = ({ source_title: title, source_id: id }: Evidence) => title ?? id;
