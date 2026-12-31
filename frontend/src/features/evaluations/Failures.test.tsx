import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { EvaluationFailures, Failure } from "../../api/proposed/evaluationFailures";
import type { EvaluationsApi } from "../../api/proposed/evaluations";
import { openApp } from "../../app/testing";
import { failuresOf, fixtureEvaluations, summarize } from "../../fixtures/evaluations";

const partialId = "eval_syn_fixture_partial";
const base = `/ai-lab/evaluations?evaluation=${partialId}`;
const address = `${base}&view=failures`;

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});

const found = fixtureEvaluations.find((item) => item.evaluation_id === partialId);
if (!found) throw new Error("Missing fixture");
const partial = failuresOf(found);

function open(path = address, answer: EvaluationFailures = partial, desktop = true) {
  const failures = vi.fn<EvaluationsApi["failures"]>(() => Promise.resolve(answer));
  const router = openApp(path, {
    fixture: true,
    desktop,
    evaluations: {
      list: () => Promise.resolve({ items: fixtureEvaluations.map(summarize) }),
      get: () => Promise.resolve(found as NonNullable<typeof found>),
      compare: () => Promise.reject(new ApiError("not-found")),
      failures,
    },
  });
  return { router, failures };
}
const rows = async () =>
  within(await screen.findByRole("region", { name: "Failures" }))
    .getAllByRole("row")
    .slice(1);
const panel = () => within(screen.getByRole("region", { name: "Failure" }));

it("tells an error from a low score", async () => {
  open();
  const [schema, recall, citation] = await rows();
  expect(schema).toHaveTextContent("Low scoreScore 0The output is not valid JSON");
  expect(recall).toHaveTextContent("Low scoreScore 0.5The search did not find this evidence");
  expect(citation).toHaveTextContent("Error, no scoreNobody could read the output");
  expect(citation).not.toHaveTextContent("Score 0");
});

it("goes from a failed check to the failures of its metric", async () => {
  const { router } = open(base);
  await userEvent.click(
    await screen.findByRole("link", { name: "See why, failures of schema.validity" }),
  );
  expect(await rows()).toHaveLength(1);
  expect(router.state.location.search).toBe(
    `?evaluation=${partialId}&view=failures&metric=schema.validity`,
  );
  await userEvent.click(screen.getByRole("link", { name: "Decision of this candidate" }));
  await userEvent.click(await screen.findByRole("link", { name: "Failures by case" }));
  expect(await rows()).toHaveLength(6);
});

it("filters by metric and kind in the address, and ignores a kind that does not exist", async () => {
  const { router } = open(`${address}&status=invented`);
  expect(await rows()).toHaveLength(6);
  await userEvent.selectOptions(screen.getByLabelText("Kind of failure"), "Error, no score");
  expect(await rows()).toHaveLength(4);
  await userEvent.selectOptions(screen.getByLabelText("Metric"), "abstention.missed");
  expect(await rows()).toHaveLength(1);
  expect(screen.getByText("1 of 6 failures")).toBeInTheDocument();
  expect(router.state.location.search).toContain("status=error&metric=abstention.missed");
  await userEvent.selectOptions(screen.getByLabelText("Metric"), "Every metric");
  expect(router.state.location.search).not.toContain("metric=");
});

it("says that a metric of the address has no failure, instead of showing the others", async () => {
  open(`${address}&metric=scope.validity`);
  expect(await screen.findByText("0 of 6 failures")).toBeInTheDocument();
  expect(screen.getByLabelText("Metric")).toHaveValue("scope.validity");
  expect(screen.queryByRole("region", { name: "Failures" })).toBeNull();
});

it("opens the failure of the address with its counts, reasons and codes, also when filtered out", async () => {
  open(`${address}&status=error&result=result_syn_fixture_partial_recall`);
  await rows();
  expect(panel().getByText("0.5, which is 1 of 2")).toBeInTheDocument();
  expect(panel().getByText("not_retrieved")).toBeInTheDocument();
  expect(panel().getByText("need_syn_fixture_2")).toBeInTheDocument();
  expect(panel().getByText("retrieval.recall_at_k").parentElement).toHaveTextContent(
    "retrieval.recall_at_k, higher is better",
  );
});

it("never shows another failure for an address that does not exist", async () => {
  open(`${address}&result=invented`);
  expect(await screen.findByText(/is not in this evaluation/)).toBeInTheDocument();
});

it("says that an error has no score, and shows a skip, a query and a new code", async () => {
  const skipped: Failure = {
    result_id: "skipped",
    metric_id: "retrieval.ndcg_at_k",
    direction: "higher",
    case_id: "case_one",
    query_id: "query_two",
    seed: 7,
    repetition: 2,
    status: "skipped",
    value: null,
    reason_code: "brand_new",
  };
  open(address, { ...partial, items: [skipped] });
  await userEvent.click(
    await screen.findByRole("button", { name: "case_one, query query_two, retrieval.ndcg_at_k" }),
  );
  expect(panel().getByText("Skipped, no score")).toBeInTheDocument();
  expect(panel().getByText("None. This is not a low score")).toBeInTheDocument();
  expect(panel().getByText("query_two")).toBeInTheDocument();
  expect(panel().getByText("brand_new")).toBeInTheDocument();
});

it("says that the scorer gave no reason", async () => {
  const [first] = partial.items;
  if (first?.status !== "success") throw new Error("Missing fixture");
  open(`${address}&result=${first.result_id}`, {
    ...partial,
    items: [{ ...first, findings: [] }],
  });
  await rows();
  expect(panel().getByText("The scorer gave no reason.")).toBeInTheDocument();
});

it("opens a drawer on a narrow screen, and gives the focus back", async () => {
  const { router } = open(address, partial, false);
  const button = await screen.findByRole("button", { name: /schema\.validity$/ });
  await userEvent.click(button);
  expect(screen.getByRole("dialog", { name: "Failure" })).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  await waitFor(() => {
    expect(button).toHaveFocus();
  });
  expect(router.state.location.search).not.toContain("result=");
});

it("says that the locked split shows no case, and not that nothing failed", async () => {
  open(address, { ...partial, split: "test", items: [] });
  expect(await screen.findByText(/This split is locked/)).toBeInTheDocument();
  expect(screen.queryByText(/No case lowered/)).toBeNull();
});

it("says that nothing failed", async () => {
  open(address, { ...partial, items: [] });
  expect(await screen.findByText(/^No case lowered a score/)).toBeInTheDocument();
});

it("hides the failures when the access ends", async () => {
  const { router, failures } = open();
  await rows();
  failures.mockRejectedValue(new ApiError("not-found"));
  await router.client.invalidateQueries();
  expect(await screen.findByText("No access")).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Failures" })).toBeNull();
});
