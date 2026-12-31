import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { problem } from "../fixtures/handlers";
import { createWorklistHandlers } from "../fixtures/worklist";
import { type Case, type CasesApi, createCasesApi } from "./cases";
import { ApiError } from "./errors";
import {
  caseKeys,
  caseQueries,
  createQueryClient,
  createRunMutation,
  newRunCommand,
} from "./queries";

const server = setupServer(...createWorklistHandlers());
// The client keeps the fetch it finds when created, so it is created after MSW starts.
let api: CasesApi;
const request = {
  policy_id: "fictional-policy-referral",
  as_of: "2026-01-20T00:00:00Z",
  configuration_id: "baseline",
};
const known = "case_syn_fixture_01";

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  api = createCasesApi("http://api.test");
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

const failure = async (promise: Promise<unknown>): Promise<ApiError> => {
  const error = await promise.then(
    () => undefined,
    (reason: unknown) => reason,
  );
  if (!(error instanceof ApiError)) throw new Error("Expected an ApiError", { cause: error });
  return error;
};

describe("cases API", () => {
  it("lists and reads cases", async () => {
    const list = await api.list();
    expect(list.count).toBe(list.items.length);
    expect((await api.get(known)).case_id).toBe(known);
  });

  it("sends the filters and the place of the next page, and nothing it was not given", async () => {
    const asked: string[] = [];
    server.use(
      http.get("*/v1/cases", ({ request: sent }) => {
        asked.push(new URL(sent.url).search);
      }),
    );
    await api.list();
    await api.list({ queue: "closed", policy_family: "fictional-policy-device" }, "place+/=");
    expect(asked[0]).toBe("");
    expect(Object.fromEntries(new URLSearchParams(asked[1]))).toEqual({
      queue: "closed",
      policy_family: "fictional-policy-device",
      after: "place+/=",
    });
  });

  it("refuses a run status that it does not know", async () => {
    const page = await api.list();
    const items = page.items.map((item) => ({ ...item, run_status: "PAUSED" }));
    server.use(http.get("*/v1/cases", () => HttpResponse.json({ ...page, items })));
    expect((await failure(api.list())).kind).toBe("contract");
  });

  it("replays the same run for the same key and refuses a different request", async () => {
    const first = await api.createRun(known, request, "key-1");
    expect(await api.createRun(known, request, "key-1")).toEqual(first);
    const changed = { ...request, configuration_id: "other" };
    expect((await failure(api.createRun(known, changed, "key-1"))).kind).toBe("conflict");
  });

  it("keeps the problem details of a missing case", async () => {
    const error = await failure(api.get("unknown"));
    expect(error).toMatchObject({ kind: "not-found", status: 404, canRetry: false });
    expect(error.problem?.trace_id).toBe("req_fixture");
  });

  it.each([
    [401, "unauthorized", false],
    [403, "not-found", false],
    [404, "not-found", false],
    [409, "conflict", false],
    [422, "invalid", false],
    [429, "rate-limited", true],
    [500, "unexpected", false],
    [503, "unavailable", true],
  ] as const)("maps %i to %s", async (status, kind, canRetry) => {
    server.use(http.get("*/v1/cases", () => problem(status, "Title", "Detail")));
    expect(await failure(api.list())).toMatchObject({ kind, status, canRetry });
  });

  it("accepts FastAPI's own 422 body, which is not a problem document", async () => {
    server.use(http.get("*/v1/cases", () => HttpResponse.json({ detail: [] }, { status: 422 })));
    const error = await failure(api.list());
    expect(error.kind).toBe("invalid");
    expect(error.problem).toBeUndefined();
  });

  it("tells a network failure from a response that breaks the contract", async () => {
    server.use(http.get("*/v1/cases", () => HttpResponse.error()));
    expect((await failure(api.list())).kind).toBe("network");
    server.use(http.get("*/v1/cases", () => HttpResponse.json({ items: [{}], count: 1 })));
    expect((await failure(api.list())).kind).toBe("contract");
    server.use(http.get("*/v1/cases", () => HttpResponse.text("<html>")));
    expect((await failure(api.list())).kind).toBe("contract");
  });

  it("does not report an aborted request as an API error", async () => {
    const reason: unknown = await api
      .list({}, null, AbortSignal.abort())
      .catch((error: unknown) => error);
    expect(reason).toMatchObject({ name: "AbortError" });
  });
});

describe("queries", () => {
  it("retries a temporary failure of a run with the same key, once accepted", async () => {
    const keys: (string | null)[] = [];
    server.use(
      http.post("*/v1/cases/:caseId/runs", ({ request: sent }) => {
        keys.push(sent.headers.get("Idempotency-Key"));
        return keys.length === 1 ? problem(503, "Unavailable", "Try again.") : undefined;
      }),
    );
    const client = createQueryClient();
    const mutation = client
      .getMutationCache()
      .build(
        client,
        client.defaultMutationOptions({ ...createRunMutation(api, "one", known), retryDelay: 0 }),
      );
    const accepted = await mutation.execute(newRunCommand(known, request));
    expect(accepted.status).toBe("QUEUED");
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
    expect(newRunCommand(known, request).idempotencyKey).not.toBe(keys[0]);
  });

  it.each([
    [404, 1],
    [503, 3],
  ])("asks for a case answered with %i %i time(s)", async (status, expected) => {
    let calls = 0;
    server.use(
      http.get("*/v1/cases/:caseId", () => {
        calls += 1;
        return problem(status, "Title", "Detail");
      }),
    );
    const query = { ...caseQueries.detail(api, "one", known), retryDelay: 0 };
    expect((await failure(createQueryClient().query(query))).status).toBe(status);
    expect(calls).toBe(expected);
  });

  it("never shares cached data between workspaces", async () => {
    const client = createQueryClient();
    await client.query(caseQueries.detail(api, "one", known));
    expect(client.getQueryData<Case>(caseKeys.detail("one", known))?.case_id).toBe(known);
    expect(client.getQueryData(caseKeys.detail("two", known))).toBeUndefined();
    expect(caseKeys.list("one")).not.toEqual(caseKeys.list("two"));
  });
});
