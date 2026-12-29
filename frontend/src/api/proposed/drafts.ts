import createClient from "openapi-fetch";
import { z } from "zod";

import { unwrap } from "../cases";
import { ApiError } from "../errors";

// GET /v1/runs/{run_id}/draft (GAP-22), GET /v1/evidence/{evidence_id} (GAP-20) and the content
// of a document version (GAP-21). The shapes
// follow spec 6.3 and 10.3 and the locators of careevidence.domain.evidence. Only the fixture
// build creates this client. operations.test.ts fails when one of the endpoints becomes real.

const requirementSchema = z.object({
  requirement_id: z.string(),
  status: z.enum(["PRESENT", "MISSING", "CONTRADICTORY", "UNVERIFIED"]),
  summary: z.string(),
  evidence_ids: z.array(z.string()),
  /** Null when there is no citation to check. */
  verification: z
    .object({
      locator_valid: z.boolean(),
      scope_valid: z.boolean(),
      applicability_valid: z.boolean(),
      /** Not in the spec example. Null when nobody checked it. */
      supported: z.boolean().nullable(),
    })
    .nullable(),
});

const draftSchema = z.object({
  run_id: z.string(),
  case_id: z.string(),
  draft_revision: z.number(),
  requirements: z.array(requirementSchema),
  warnings: z.array(z.string()),
});

const locatorSchema = z.discriminatedUnion("kind", [
  z.object({
    kind: z.literal("page"),
    page: z.number(),
    /** Left, top, right and bottom, 0 to 1, on the page as shown. */
    box: z.tuple([z.number(), z.number(), z.number(), z.number()]),
    /** Row and column, when the text is in a table. */
    cell: z.tuple([z.number(), z.number()]).nullable(),
  }),
  z.object({ kind: z.literal("fhir"), reference: z.string(), json_pointer: z.string() }),
  z.object({
    kind: z.literal("policy"),
    policy_id: z.string(),
    revision: z.string(),
    section: z.string(),
    effective_from: z.string(),
  }),
]);

const evidenceSchema = z.object({
  evidence_id: z.string(),
  source_id: z.string(),
  source_title: z.string(),
  source_version: z.string(),
  source_sha256: z.string(),
  quote: z.string(),
  retrieved_at: z.string(),
  locator: locatorSchema,
});

/** Not "instanceof", which fails for a buffer made in another realm. */
const contentSchema = z.custom<ArrayBuffer>(
  (value) => Object.prototype.toString.call(value) === "[object ArrayBuffer]",
);

export type Requirement = z.infer<typeof requirementSchema>;
export type RequirementStatus = Requirement["status"];
export type Verification = NonNullable<Requirement["verification"]>;
export type Draft = z.infer<typeof draftSchema>;
export type Evidence = z.infer<typeof evidenceSchema>;
export type Locator = Evidence["locator"];
export type PageLocator = Extract<Locator, { kind: "page" }>;

interface Answer<T> {
  200: { content: { "application/json": T } };
}

interface ProposedPaths {
  "/v1/runs/{run_id}/draft": {
    get: { parameters: { path: { run_id: string } }; responses: Answer<Draft> };
  };
  "/v1/evidence/{evidence_id}": {
    get: { parameters: { path: { evidence_id: string } }; responses: Answer<Evidence> };
  };
  "/v1/documents/{document_id}/versions/{version_id}/content": {
    get: {
      parameters: { path: { document_id: string; version_id: string } };
      responses: { 200: { content: { "application/pdf": ArrayBuffer } } };
    };
  };
}

export interface DraftsApi {
  /** Refuses the draft of another case, so an edited address never mixes two cases. */
  get(caseId: string, runId: string, signal?: AbortSignal): Promise<Draft>;
  getEvidence(evidenceId: string, signal?: AbortSignal): Promise<Evidence>;
  /** The whole PDF of one exact version. */
  getContent(documentId: string, versionId: string, signal?: AbortSignal): Promise<ArrayBuffer>;
}

export function createDraftsApi(baseUrl: string): DraftsApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  return {
    get: async (caseId, runId, signal) => {
      const draft = await unwrap(
        client.GET("/v1/runs/{run_id}/draft", {
          params: { path: { run_id: runId } },
          ...abortable(signal),
        }),
        draftSchema,
        signal,
      );
      if (draft.case_id !== caseId) throw new ApiError("not-found");
      return draft;
    },
    getEvidence: (evidenceId, signal) =>
      unwrap(
        client.GET("/v1/evidence/{evidence_id}", {
          params: { path: { evidence_id: evidenceId } },
          ...abortable(signal),
        }),
        evidenceSchema,
        signal,
      ),
    getContent: (documentId, versionId, signal) =>
      unwrap(
        client.GET("/v1/documents/{document_id}/versions/{version_id}/content", {
          params: { path: { document_id: documentId, version_id: versionId } },
          parseAs: "arrayBuffer",
          ...abortable(signal),
        }),
        contentSchema,
        signal,
      ),
  };
}
