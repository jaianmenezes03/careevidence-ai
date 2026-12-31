// Runs against a real local API: "uv run poe api", then "npm run test:live".
import { expect, it } from "vitest";

import { createCasesApi } from "./cases";
import { newRunCommand } from "./queries";

const base = process.env.API_URL ?? "http://127.0.0.1:8000";
const identity = (patients: string) => ({
  "X-Dev-Actor-Id": "live-test",
  "X-Dev-Tenant-Id": "tenant_alpha",
  "X-Dev-Roles": "reviewer",
  "X-Dev-Patients": patients,
});
const api = createCasesApi(base, identity("patient_syn_01"));
const request = {
  policy_id: "fictional-policy-referral",
  as_of: "2026-01-20T00:00:00Z",
  configuration_id: "baseline",
};

it("reads only the assigned patient and creates one run per key", async () => {
  const { items, totals } = await api.list();
  expect(items.map((item) => item.patient_id)).toEqual(["patient_syn_01", "patient_syn_01"]);
  expect(totals.all).toBe(2);
  const caseId = items[0]?.case_id ?? "";
  expect(await api.get(caseId)).toEqual(items[0]);

  const { idempotencyKey } = newRunCommand(caseId, request);
  const run = await api.createRun(caseId, request, idempotencyKey);
  expect(run.status).toBe("QUEUED");
  expect(await api.get(caseId)).toMatchObject({ latest_run_id: run.run_id, run_status: "QUEUED" });
  const running = await api.list({ queue: "running" });
  expect(running.items.map((item) => item.case_id)).toEqual([caseId]);
  expect((await api.createRun(caseId, request, idempotencyKey)).run_id).toBe(run.run_id);
  await expect(
    api.createRun(caseId, { ...request, configuration_id: "other" }, idempotencyKey),
  ).rejects.toMatchObject({ kind: "conflict", problem: { status: 409 } });
  await expect(api.createRun(caseId, request, " ")).rejects.toMatchObject({ kind: "invalid" });
});

it("gets 401 without identity, and 404 for another patient's case", async () => {
  await expect(createCasesApi(base).list()).rejects.toMatchObject({ kind: "unauthorized" });
  const other = createCasesApi(base, identity("patient_syn_02"));
  const hidden = (await other.list()).items[0]?.case_id ?? "";
  expect(hidden).not.toBe("");
  await expect(api.get(hidden)).rejects.toMatchObject({ kind: "not-found" });
});
