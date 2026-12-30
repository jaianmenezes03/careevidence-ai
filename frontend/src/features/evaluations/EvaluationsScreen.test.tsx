import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { Evaluation, EvaluationsApi, Gate, GateCheck } from "../../api/proposed/evaluations";
import { openApp } from "../../app/testing";
import { fixtureEvaluations, summarize } from "../../fixtures/evaluations";

const base = "/ai-lab/evaluations";
const refusedId = "eval_syn_fixture_late_context";

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});

const fixtureApi = (items: Evaluation[]): EvaluationsApi => ({
  list: () => Promise.resolve({ items: items.map(summarize) }),
  get: (id) => {
    const found = items.find((item) => item.evaluation_id === id);
    return found ? Promise.resolve(found) : Promise.reject(new ApiError("not-found"));
  },
  failures: () => Promise.reject(new ApiError("not-found")),
  compare: () => Promise.reject(new ApiError("not-found")),
});
const open = (path = base, items = fixtureEvaluations) =>
  openApp(path, { evaluations: fixtureApi(items), fixture: true });
const gates = async () => within(await screen.findByRole("list", { name: "Gates" }));
const checks = async (gateId: string) =>
  within(await screen.findByRole("region", { name: `Checks of ${gateId}` }));

const check: GateCheck = {
  metric_id: "abstention.missed",
  rule: "mean",
  threshold: 0.05,
  status: "pass",
  reason: null,
  value: 0.01,
  planned: 4,
  missing: 0,
  status_counts: { success: 4, error: 0, not_applicable: 0, skipped: 0 },
  other_scorers: 0,
  imperfect: [],
};
/** One gate with one check, hand-written for a state that no simulated candidate has. */
function withCheck(
  changes: Partial<GateCheck>,
  decision: Partial<Evaluation["decision"]> = {},
): Evaluation[] {
  const [first] = fixtureEvaluations;
  if (!first) throw new Error("Missing fixture");
  const changed = { ...check, ...changes };
  const gate: Gate = {
    gate_id: "G-ONE",
    severity: "quality",
    required: true,
    status: changed.status,
    reasons: changed.reason ? [changed.reason] : [],
    checks: [changed],
    not_covered: [],
  };
  return [{ ...first, decision: { ...first.decision, ...decision, gates: [gate] } }];
}

it("lists the evaluations, and always marks a simulated one", async () => {
  open();
  const table = within(await screen.findByRole("table"));
  const [first, second] = table.getAllByRole("row").slice(1);
  expect(first).toHaveTextContent(/candidate_late_context.*FailedSimulated/);
  expect(second).toHaveTextContent(/candidate_clean.*InconclusiveSimulated/);
  await userEvent.click(table.getByRole("link", { name: "candidate_clean" }));
  expect(await screen.findByRole("heading", { name: "candidate_clean" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("link", { name: "All evaluations" }));
  expect(await screen.findByRole("region", { name: "Evaluations" })).toBeInTheDocument();
  expect(document.title).toBe("Evaluation studio | CareEvidence AI");
});

it("says why a candidate was refused, and what nobody measures", async () => {
  open(`${base}?evaluation=${refusedId}`);
  expect(await screen.findByText(/so this candidate is refused/)).toBeInTheDocument();
  expect(screen.getByText(/The targets are provisional/)).toBeInTheDocument();
  expect(screen.getByText(/No candidate ran/)).toBeInTheDocument();
  expect((await gates()).getAllByRole("heading", { level: 3 })).toHaveLength(15);
  const temporal = (await checks("G-TEMPORAL")).getAllByRole("row");
  expect(temporal[3]).toHaveTextContent(
    "temporal.context_validityEvery score has to be the best possibleFailedMean 0.51 scored of 2 planned, 1 not applicableAt least one score is not the best possibleBelow the best score: case_gate_answered",
  );
  expect(screen.getByText("No submission to a real payer")).toBeInTheDocument();
});

it("filters the gates in the address, and ignores a status that does not exist", async () => {
  const router = open(`${base}?evaluation=${refusedId}&gates=invented`);
  expect((await gates()).getAllByRole("heading", { level: 3 })).toHaveLength(15);
  await userEvent.selectOptions(screen.getByLabelText("Gate status"), "Failed");
  expect(router.state.location.search).toBe(`?evaluation=${refusedId}&gates=fail`);
  expect((await gates()).getByRole("heading", { level: 3 })).toHaveTextContent("G-TEMPORAL");
  expect(screen.getByText("1 of 15 gates")).toBeInTheDocument();
});

it("shows a missing value as missing, with its counts, and never as zero", async () => {
  open(
    `${base}?evaluation=${refusedId}`,
    withCheck({
      value: null,
      status: "inconclusive",
      reason: "missing_results",
      missing: 1,
      other_scorers: 2,
      status_counts: { success: 0, error: 1, not_applicable: 1, skipped: 1 },
    }),
  );
  const [, row] = (await checks("G-ONE")).getAllByRole("row");
  expect(row).toHaveTextContent(
    "InconclusiveNo value0 scored of 4 planned, 1 missing, 1 with an error, 1 skipped, 1 not applicable, 2 from another scorer, not countedSome planned results are missing",
  );
});

it("says at most for a metric where lower is better, and at least for the others", async () => {
  open(`${base}?evaluation=${refusedId}`);
  expect((await checks("G-ABSTAIN")).getByText("Mean of at most 0.05")).toBeInTheDocument();
  expect((await checks("G-RETRIEVAL")).getByText("Mean of at least 0.85")).toBeInTheDocument();
  expect((await checks("G-RETRIEVAL")).getByText("Only has to be measured")).toBeInTheDocument();
});

it("never rounds a value up to its target", async () => {
  open(`${base}?evaluation=${refusedId}`, withCheck({ value: 0.0500004, status: "fail" }));
  expect((await checks("G-ONE")).getByText("Mean 0.0500004")).toBeInTheDocument();
});

it("says which queries a check counts", async () => {
  open(
    `${base}?evaluation=${refusedId}`,
    withCheck({ queries: { wording: "paraphrase", channel: null } }),
  );
  expect(
    (await checks("G-ONE")).getByText("Only queries with wording paraphrase"),
  ).toBeInTheDocument();
});

it("shows an approval only without a blocker, and names no case of the locked split", async () => {
  open(
    `${base}?evaluation=${refusedId}`,
    withCheck(
      {},
      {
        status: "pass",
        blockers: [],
        refused_by: [],
        undecided: [],
        policy_status: "frozen",
        origin: "measured",
        split: "test",
      },
    ),
  );
  expect(await screen.findByText("Every required gate passed.")).toBeInTheDocument();
  expect(screen.getByText("Measured")).toBeInTheDocument();
  expect(screen.getByText(/This split is locked/)).toBeInTheDocument();
  expect(screen.queryByText("Why nobody can be approved here")).toBeNull();
});

it("says that nobody was evaluated", async () => {
  open(base, []);
  expect(await screen.findByText(/^No candidate was evaluated/)).toBeInTheDocument();
});

it("hides the decision when the access ends", async () => {
  const get = vi.fn<EvaluationsApi["get"]>((id) => fixtureApi(fixtureEvaluations).get(id));
  const { client } = openApp(`${base}?evaluation=${refusedId}`, {
    evaluations: { ...fixtureApi(fixtureEvaluations), get },
    fixture: true,
  });
  await gates();
  get.mockRejectedValue(new ApiError("not-found"));
  await client.invalidateQueries();
  expect(await screen.findByText("No access")).toBeInTheDocument();
  expect(screen.queryByRole("list", { name: "Gates" })).toBeNull();
});
