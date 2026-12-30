import createClient from "openapi-fetch";

import { unwrap } from "../cases";
import { ApiError } from "../errors";
import { z } from "../zod";

// What the tools and the current person may do in one run (GAP-80). The names follow the tool
// definitions of ADR-033. Only the fixture build creates this client. operations.test.ts fails when
// the endpoint becomes real.

const countSchema = z.number().int().positive();

const toolSchema = z
  .object({
    name: z.string().min(1),
    version: z.string(),
    description: z.string(),
    /** Covers name, version, description, roles, limits and schemas. */
    definition_sha256: z.string().regex(/^[0-9a-f]{64}$/),
    /** The gateway has no tool that writes, so any other value is refused. */
    access: z.literal("read"),
    limits: z.object({ records: countSchema, bytes: countSchema, seconds: z.number().positive() }),
    // Denied by default: only the exact word allows a tool.
    state: z.enum(["allowed", "denied"]).catch("denied"),
    /** An open code, such as "role" or "not_registered". */
    denied_reason: z.string().nullable(),
  })
  .refine(
    ({ state, denied_reason }) => state === "denied" || denied_reason === null,
    "An allowed tool has a reason to be denied",
  );

const codesSchema = z.array(z.string().min(1));

export const permissionsSchema = z
  .object({
    run_id: z.string(),
    case_id: z.string(),
    /** The server reads permissions again on every call, so this answer can get old. */
    observed_at: z.string(),
    roles: codesSchema,
    tools: z.array(toolSchema),
    /** What only a person does. The draft says if this person may do it now. */
    human_only: codesSchema,
    /** What nobody can allow. */
    always_blocked: codesSchema,
  })
  .refine(
    ({ tools }) => new Set(tools.map(({ name }) => name)).size === tools.length,
    "A tool appears twice",
  )
  .refine(
    ({ human_only, always_blocked }) => !human_only.some((code) => always_blocked.includes(code)),
    "An action is both blocked and possible for a person",
  );

export type RunPermissions = z.infer<typeof permissionsSchema>;
export type ToolPermission = RunPermissions["tools"][number];

interface ProposedPaths {
  "/v1/runs/{run_id}/permissions": {
    get: {
      parameters: { path: { run_id: string } };
      responses: { 200: { content: { "application/json": RunPermissions } } };
    };
  };
}

export interface PermissionsApi {
  /** Refuses the permissions of another run. */
  get(runId: string, signal?: AbortSignal): Promise<RunPermissions>;
}

export function createPermissionsApi(baseUrl: string): PermissionsApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  return {
    get: async (runId, signal) => {
      const permissions = await unwrap(
        client.GET("/v1/runs/{run_id}/permissions", {
          params: { path: { run_id: runId } },
          ...(signal ? { signal } : {}),
        }),
        permissionsSchema,
        signal,
      );
      if (permissions.run_id !== runId) throw new ApiError("contract");
      return permissions;
    },
  };
}
