import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, it } from "vitest";

import { problem } from "../fixtures/handlers";
import { createEvidenceApi, type EvidenceApi } from "./evidence";
import type { components } from "./generated/schema";
import { createQueryClient, evidenceQueries } from "./queries";

// As the real API answers, typed by its OpenAPI document.
const answer: components["schemas"]["EvidenceDTO"] = {
  evidence_id: "ev_syn_1",
  source_id: "labdoc_syn_1",
  source_title: null,
  source_version: "v1",
  source_sha256: "0".repeat(64),
  quote: "74.51",
  recorded_at: "2026-03-01T00:00:00Z",
  effective_at: null,
  supersedes: null,
  locator: { kind: "page", page: 1, box: [0.1, 0.2, 0.3, 0.4], cell: [1, 1], span: [0, 5] },
};
const server = setupServer();
let api: EvidenceApi;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  api = createEvidenceApi("http://api.test", { "X-Test": "yes" });
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

const reply = (body: object) => {
  server.use(http.get("*/v1/evidence/:id", () => HttpResponse.json(body)));
};

it("reads a citation of a page, without a title", async () => {
  reply(answer);
  expect(await api.get("ev_syn_1", null)).toEqual(answer);
});

it("refuses an answer outside the contract", async () => {
  reply({ ...answer, locator: { ...answer.locator, box: [0.1, 0.2] } });
  await expect(api.get("ev_syn_1", null)).rejects.toMatchObject({ kind: "contract" });
});

const records: [string, components["schemas"]["EvidenceDTO"]["locator"]][] = [
  ["a FHIR record", { kind: "fhir", reference: "Coverage/1/_history/2", json_pointer: "/status" }],
  [
    "a policy",
    {
      kind: "policy",
      policy_id: "fictional-policy-referral",
      revision: "r2",
      section: "signed-referral",
      effective_from: "2026-01-01T00:00:00Z",
    },
  ],
];

it.each(records)("reads the citation of %s, which may have no date", async (_, locator) => {
  const record = { ...answer, recorded_at: null, locator };
  reply(record);
  expect(await api.get("ev_syn_1", null)).toEqual(record);
});

it("refuses a kind of place that it does not know", async () => {
  reply({ ...answer, locator: { kind: "image", reference: "x" } });
  await expect(api.get("ev_syn_1", null)).rejects.toMatchObject({ kind: "contract" });
});

it("reads the bytes of one exact version", async () => {
  server.use(
    http.get("*/v1/documents/doc/versions/v2/content", ({ request }) =>
      request.headers.get("X-Test") === "yes"
        ? HttpResponse.arrayBuffer(new Uint8Array([37, 80, 68, 70]).buffer)
        : problem(401, "Unauthorized", "No identity."),
    ),
  );
  expect([...new Uint8Array(await api.getContent("doc", "v2", null))]).toEqual([37, 80, 68, 70]);
});

it.each([
  [404, "not-found", false],
  [502, "unavailable", true],
])("turns %i into %s", async (status, kind, canRetry) => {
  server.use(http.get("*/v1/*", () => problem(status, "Title", "Detail")));
  await expect(api.get("ev_syn_1", null)).rejects.toMatchObject({ kind, canRetry });
  await expect(api.getContent("doc", "v1", null)).rejects.toMatchObject({ kind, canRetry });
});

it("names the run in both reads, and only inside a run", async () => {
  const asked: string[] = [];
  server.use(
    http.get("*/v1/evidence/:id", ({ request }) => {
      asked.push(new URL(request.url).search);
      return HttpResponse.json(answer);
    }),
    http.get("*/v1/documents/doc/versions/v1/content", ({ request }) => {
      asked.push(new URL(request.url).search);
      return HttpResponse.arrayBuffer(new ArrayBuffer(4));
    }),
  );
  await api.get("ev_syn_1", "run_syn_1");
  await api.getContent("doc", "v1", "run_syn_1");
  await api.get("ev_syn_1", null);
  await api.getContent("doc", "v1", null);
  expect(asked).toEqual(["?run_id=run_syn_1", "?run_id=run_syn_1", "", ""]);
});

it("reads a document again in another run, so each audit has its own read", async () => {
  const asked: (string | null)[] = [];
  server.use(
    http.get("*/v1/documents/doc/versions/v1/content", ({ request }) => {
      asked.push(new URL(request.url).searchParams.get("run_id"));
      return HttpResponse.arrayBuffer(new ArrayBuffer(4));
    }),
  );
  const client = createQueryClient();
  for (const runId of ["run_syn_1", "run_syn_1", "run_syn_2", null]) {
    await client.query(evidenceQueries.content(api, "current", "doc", "v1", runId));
  }
  expect(asked).toEqual(["run_syn_1", "run_syn_2", null]);
});
