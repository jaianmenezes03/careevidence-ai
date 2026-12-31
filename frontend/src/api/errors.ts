import type { components } from "./generated/schema";
import { z } from "./zod";

export type ProblemDetails = components["schemas"]["ProblemDetails"];

const problemSchema = z.object({
  type: z.string(),
  title: z.string(),
  status: z.number(),
  detail: z.string(),
  trace_id: z.string(),
}) satisfies z.ZodType<ProblemDetails>;

export type ApiErrorKind =
  | "unauthorized"
  | "not-found"
  | "conflict"
  | "invalid"
  | "rate-limited"
  | "unavailable"
  | "network"
  | "contract"
  | "unexpected";

const kindByStatus: Partial<Record<number, ApiErrorKind>> = {
  401: "unauthorized",
  // Same answer as 404, so the UI never hints that something exists.
  403: "not-found",
  404: "not-found",
  409: "conflict",
  422: "invalid",
  429: "rate-limited",
  502: "unavailable",
  503: "unavailable",
  504: "unavailable",
};

export class ApiError extends Error {
  override readonly name = "ApiError";

  constructor(
    readonly kind: ApiErrorKind,
    readonly status?: number,
    /** Present only when the server sent a valid problem document. */
    readonly problem?: ProblemDetails,
    options?: ErrorOptions,
  ) {
    super(problem?.title ?? kind, options);
  }

  get canRetry(): boolean {
    return ["network", "unavailable", "rate-limited"].includes(this.kind);
  }
}

export const errorKind = (error: Error): ApiErrorKind =>
  error instanceof ApiError ? error.kind : "unexpected";

export function errorFromResponse(response: Response, body: unknown): ApiError {
  const problem = problemSchema.safeParse(body);
  return new ApiError(
    kindByStatus[response.status] ?? "unexpected",
    response.status,
    problem.success ? problem.data : undefined,
  );
}
