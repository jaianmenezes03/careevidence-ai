// @vitest-environment node
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, expectTypeOf, it } from "vitest";

import { fixtureDraft } from "../fixtures/drafts";
import { createRunFixtures } from "../fixtures/runs";
import { createPermissionsApi, type PermissionsApi, type RunPermissions } from "./permissions";
import type { components } from "./generated/schema";

const server = setupServer(...createRunFixtures().handlers);
const REVIEW_RUN = fixtureDraft.run_id;
let api: PermissionsApi;
let permissions: RunPermissions;

beforeAll(async () => {
  server.listen({ onUnhandledFrame: "error" });
  api = createPermissionsApi("http://api.test");
  permissions = await api.get(REVIEW_RUN);
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

it("takes every answer that the real contract allows", () => {
  expectTypeOf<components["schemas"]["RunPermissionsDTO"]>().toExtend<RunPermissions>();
});

const answer = (body: object) => {
  server.use(http.get("*/v1/runs/:id/permissions", () => HttpResponse.json(body)));
  return api.get(REVIEW_RUN);
};
const changeFirst = (values: object) => ({
  ...permissions,
  tools: permissions.tools.map((tool, index) => (index === 0 ? { ...tool, ...values } : tool)),
});

it("reads the permissions of a run", () => {
  expect(permissions.case_id).toBe(fixtureDraft.case_id);
  expect(permissions.tools.filter(({ state }) => state === "allowed")).toHaveLength(3);
});

it("answers an unknown run with not found", async () => {
  await expect(api.get("invented")).rejects.toMatchObject({ kind: "not-found" });
});

it.each([["paused"], ["ALLOWED"], [true], [null], [undefined]])(
  "takes the unknown state %s for denied",
  async (state) => {
    expect((await answer(changeFirst({ state }))).tools[0]?.state).toBe("denied");
  },
);

it.each<[string, () => object]>([
  ["the permissions of another run", () => ({ ...permissions, run_id: "other" })],
  ["a tool that writes", () => changeFirst({ access: "write" })],
  ["a denied tool that writes", () => changeFirst({ access: "write", state: "denied" })],
  ["an allowed tool with a reason to be denied", () => changeFirst({ denied_reason: "role" })],
  ["a tool without limits", () => changeFirst({ limits: undefined })],
  [
    "a tool listed twice",
    () => ({ ...permissions, tools: [...permissions.tools, permissions.tools[0]] }),
  ],
  [
    "a blocked action that a person may do",
    () => ({ ...permissions, human_only: ["clinical_decision"] }),
  ],
  ["an answer without the blocked actions", () => ({ ...permissions, always_blocked: undefined })],
])("refuses %s", async (_, body) => {
  await expect(answer(body())).rejects.toMatchObject({ kind: "contract" });
});
