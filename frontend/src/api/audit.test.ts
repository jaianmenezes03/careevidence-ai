// @vitest-environment node
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, expectTypeOf, it } from "vitest";

import { fixtureDraft } from "../fixtures/drafts";
import { createRunFixtures } from "../fixtures/runs";
import { type AuditApi, type AuditFilter, type AuditPage, createAuditApi } from "./audit";
import type { components } from "./generated/schema";

const server = setupServer(...createRunFixtures().handlers);
const REVIEW_RUN = fixtureDraft.run_id;
let api: AuditApi;
let first: AuditPage;

beforeAll(async () => {
  server.listen({ onUnhandledFrame: "error" });
  api = createAuditApi("http://api.test");
  first = await api.list(REVIEW_RUN, {}, null);
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

it("takes every answer that the real contract allows", () => {
  expectTypeOf<components["schemas"]["RunAuditDTO"]>().toExtend<AuditPage>();
});

const answer = (body: object, filter: AuditFilter = {}, after: string | null = null) => {
  server.use(http.get("*/v1/runs/:id/audit-events", () => HttpResponse.json(body)));
  return api.list(REVIEW_RUN, filter, after);
};
const changeFirst = (values: object) => ({
  ...first,
  items: first.items.map((item, index) => (index === 0 ? { ...item, ...values } : item)),
});

it("reads every page once, the newest first", async () => {
  expect(first.items).toHaveLength(10);
  const second = await api.list(REVIEW_RUN, {}, first.next_after);
  expect(second.next_after).toBeNull();
  const events = [...first.items, ...second.items];
  expect(new Set(events.map(({ audit_id }) => audit_id)).size).toBe(12);
  const times = events.map(({ created_at }) => created_at);
  expect(times).toEqual([...times].sort().reverse());
});

it("sends the filters to the server", async () => {
  const { items } = await api.list(
    REVIEW_RUN,
    { action: "evidence.read", outcome: "denied" },
    null,
  );
  expect(items.map(({ reason }) => reason)).toEqual(["patient_scope"]);
});

it("answers an unknown run with not found, and a run without events with an empty page", async () => {
  await expect(api.list("invented", {}, null)).rejects.toMatchObject({ kind: "not-found" });
  const empty = await api.list("run_syn_fixture_case_05", {}, null);
  expect(empty).toMatchObject({ items: [], next_after: null });
});

it("drops a field that the contract does not have", async () => {
  const page = await answer(changeFirst({ quote: "text of a patient" }));
  expect(JSON.stringify(page)).not.toContain("text of a patient");
});

it.each([["two words"], [""], ["x".repeat(65)]])(
  "keeps the page when a request ID is not one: %j",
  async (correlation_id) => {
    const { items } = await answer(changeFirst({ correlation_id }));
    expect(items).toHaveLength(10);
    expect(items[0]?.correlation_id).toBeNull();
    expect(items[1]?.correlation_id).toBe(first.items[1]?.correlation_id);
  },
);

it.each<[string, () => object, AuditFilter?, string?]>([
  ["the events of another run", () => ({ ...first, run_id: "other" })],
  ["an event listed twice", () => ({ ...first, items: [first.items[0], first.items[0]] })],
  ["an unknown outcome", () => changeFirst({ outcome: "maybe" })],
  ["a sentence as a reason", () => changeFirst({ reason: "Jane Example has no access" })],
  ["a sentence as a resource", () => changeFirst({ resource_ref: "Report of Jane Example" })],
  ["an event outside the filter", () => first, { outcome: "denied" }],
  ["a cursor that does not move", () => ({ ...first, next_after: "same" }), {}, "same"],
])("refuses %s", async (_, body, filter, after) => {
  await expect(answer(body(), filter, after)).rejects.toMatchObject({ kind: "contract" });
});
