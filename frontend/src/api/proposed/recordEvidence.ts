import { evidenceSchema, pageLocatorSchema } from "../evidence";
import { z } from "../zod";

// Citations of a FHIR record or of a policy (GAP-25). The real API only reads citations of a page.
// The locators follow careevidence.domain.evidence. Only the fixture build uses this schema.
const locatorSchema = z.discriminatedUnion("kind", [
  pageLocatorSchema,
  z.object({ kind: z.literal("fhir"), reference: z.string(), json_pointer: z.string() }),
  z.object({
    kind: z.literal("policy"),
    policy_id: z.string(),
    revision: z.string(),
    section: z.string(),
    effective_from: z.string(),
  }),
]);

export const anyEvidenceSchema = evidenceSchema.extend({
  /** Null when the source does not say. */
  recorded_at: z.string().nullable(),
  locator: locatorSchema,
});

export type Evidence = z.infer<typeof anyEvidenceSchema>;
export type Locator = Evidence["locator"];
