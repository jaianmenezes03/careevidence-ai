import { z } from "../zod";

// What a decision and a comparison have in common (GAP-60).

/** Locked until the release evaluation (ADR-013). */
export const HELD_OUT_SPLIT = "test";

export const originSchema = z.enum(["measured", "simulated"]);
export const directionSchema = z.enum(["higher", "lower"]);
export const statusCountsSchema = z.object({
  success: z.number(),
  error: z.number(),
  not_applicable: z.number(),
  skipped: z.number(),
});
