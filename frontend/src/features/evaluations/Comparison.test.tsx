import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type {
  EvaluationComparison,
  MetricComparison,
} from "../../api/proposed/evaluationComparison";
import type { EvaluationsApi } from "../../api/proposed/evaluations";
import { openApp } from "../../app/testing";
import { fixtureComparisons, fixtureEvaluations, summarize } from "../../fixtures/evaluations";

const lateId = "eval_syn_fixture_late_context";
const cleanId = "eval_syn_fixture_clean";
const address = (baseline: string) =>
  `/ai-lab/evaluations?evaluation=${lateId}&baseline=${baseline}`;

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});

const [comparison] = fixtureComparisons;
if (!comparison) throw new Error("Missing fixture");
const { baseline, challenger, plan } = comparison;

function open(path: string, answer?: EvaluationComparison, evaluations = fixtureEvaluations) {
  const compare = vi.fn<EvaluationsApi["compare"]>((id, baselineId) => {
    const found =
      answer ??
      fixtureComparisons.find(
        (item) =>
          item.challenger.evaluation_id === id && item.baseline.evaluation_id === baselineId,
      );
    return found ? Promise.resolve(found) : Promise.reject(new ApiError("not-found"));
  });
  const router = openApp(path, {
    fixture: true,
    evaluations: {
      list: () => Promise.resolve({ items: evaluations.map(summarize) }),
      get: (id) => {
        const found = evaluations.find((item) => item.evaluation_id === id);
        return found ? Promise.resolve(found) : Promise.reject(new ApiError("not-found"));
      },
      failures: () => Promise.reject(new ApiError("not-found")),
      compare,
    },
  });
  return { router, compare };
}
async function row(metricId: string) {
  const table = within(await screen.findByRole("region", { name: "Comparison by metric" }));
  const found = table.getByText(metricId).closest("tr");
  if (!found) throw new Error("Missing row");
  return found;
}
const withOutcome = (outcome: MetricComparison["outcome"]): EvaluationComparison => ({
  ...comparison,
  metrics: comparison.metrics.slice(0, 1).map((metric) => ({ ...metric, outcome })),
});

it("goes from a decision to a comparison, and keeps the baseline in the address", async () => {
  const { router, compare } = open(`/ai-lab/evaluations?evaluation=${lateId}&gates=fail`);
  await userEvent.click(
    await screen.findByRole("link", { name: "Compare with another candidate" }),
  );
  expect(await screen.findByText(/^Choose the baseline/)).toBeInTheDocument();
  expect(compare).not.toHaveBeenCalled();
  const choice = await screen.findByLabelText("Baseline");
  expect(within(choice).queryByText(/candidate_late_context/)).toBeNull();
  await userEvent.selectOptions(choice, cleanId);
  expect(router.state.location.search).toBe(`?evaluation=${lateId}&baseline=${cleanId}`);
  await row("retrieval.recall_at_k");
  await userEvent.click(screen.getByRole("link", { name: "Decision of this candidate" }));
  expect(await screen.findByRole("list", { name: "Gates" })).toBeInTheDocument();
});

it("shows a gain with its interval, its corrected p-value and both counts", async () => {
  open(address(cleanId));
  expect(await row("retrieval.recall_at_k")).toHaveTextContent(
    "Higher is betterBaseline: 44 scored, 4 not applicableChallenger: 44 scored, 4 not applicableBetterGain +0.06, interval from +0.02 to +0.1The whole interval is above zeroCorrected p-value 0.024, 0.004 before the correction23 independent groups, 44 pairs of scores",
  );
  expect(await row("temporal.context_validity")).toHaveTextContent(
    /Not proven betterGain -0.31.*The whole interval is below zero/,
  );
  expect(await row("retrieval.ndcg_at_k")).toHaveTextContent("The interval includes zero");
  expect(screen.getAllByText("Simulated")).toHaveLength(2);
  expect(screen.getByText(/No candidate ran/)).toBeInTheDocument();
  expect(screen.getByText(/not the confirmation split/)).toBeInTheDocument();
});

it("does not call a gain better when the correction takes it away, and explains lower", async () => {
  open(address(cleanId));
  const missed = await row("abstention.missed");
  expect(missed).toHaveTextContent(/Lower is better.*Not proven betterGain \+0.05/);
  expect(missed).toHaveTextContent("Corrected p-value 0.15");
  expect(screen.getByText(/also when lower is better/)).toBeInTheDocument();
});

it("shows no gain and no interval without an estimate, and says why", async () => {
  open(address(cleanId));
  const missing = await row("citation.validity");
  expect(missing).toHaveTextContent(/2 with an error.*No estimateAt least one case has no score/);
  const few = await row("abstention.needless");
  expect(few).toHaveTextContent(/No estimateThere are fewer independent groups.*7 independent/);
  const different = await row("schema.validity");
  expect(different).toHaveTextContent("Not comparableThe versions of the scorer are different.");
  for (const item of [missing, few, different]) {
    expect(item).not.toHaveTextContent(/Gain|p-value/);
    expect(within(item).queryByTestId("interval")).toBeNull();
  }
  expect(screen.getAllByTestId("interval")).toHaveLength(4);
});

it("draws the numbers of the text on one scale, with zero in the middle", async () => {
  open(address(cleanId));
  const drawing = within(await row("temporal.context_validity")).getByTestId("interval");
  const [zero, interval] = drawing.querySelectorAll("line");
  expect(zero).toHaveAttribute("x1", "50%");
  expect(interval).toHaveAttribute("x1", "2%");
  expect(screen.getByText(/from -0.42 to \+0.42/)).toBeInTheDocument();
});

it("compares nothing between two datasets, and has no scale then", async () => {
  open(address(cleanId), {
    ...withOutcome({ kind: "not_comparable", obstacles: ["dataset_version", "split"] }),
    baseline: { ...baseline, dataset_version: "fixtures-0", split: "validation" },
  });
  expect(await row("temporal.context_validity")).toHaveTextContent(
    "Not comparableThe dataset versions are different. The splits are different.",
  );
  expect(screen.getByText("Dataset fixtures-0, split validation")).toBeInTheDocument();
  expect(screen.queryByText(/Every drawing goes/)).toBeNull();
  expect(screen.getByText(/of which this page shows 1/)).toBeInTheDocument();
});

it("does not take equal groups for certainty, and knows the confirmation split", async () => {
  const same = { gain: 0.1, low: 0.1, high: 0.1, p_value: 0.001, adjusted_p_value: 0.007 };
  open(address(cleanId), {
    ...withOutcome({ kind: "estimate", clusters: 20, pairs: 20, won: true, ...same }),
    baseline: { ...baseline, origin: "measured", split: "confirmation" },
    challenger: { ...challenger, origin: "measured", split: "confirmation" },
    plan,
  });
  expect(await row("temporal.context_validity")).toHaveTextContent("not a proof of certainty");
  expect(screen.queryByText(/not the confirmation split/)).toBeNull();
  expect(screen.queryByText(/No candidate ran/)).toBeNull();
});

it("says that no metric was compared", async () => {
  open(address(cleanId), { ...comparison, metrics: [] });
  expect(await screen.findByText("No metric was compared.")).toBeInTheDocument();
});

it("never asks for a candidate against itself", async () => {
  const { compare } = open(address(lateId));
  expect(await screen.findByText(/cannot be compared with itself/)).toBeInTheDocument();
  expect(compare).not.toHaveBeenCalled();
});

it("shows no other comparison for a baseline that does not exist", async () => {
  open(address("invented"));
  expect(await screen.findByText("No access")).toBeInTheDocument();
  expect(await screen.findByLabelText("Baseline")).toHaveValue("");
  expect(screen.queryByRole("region", { name: "Comparison by metric" })).toBeNull();
});

it("says that there is nothing to compare with", async () => {
  open(address(""), undefined, fixtureEvaluations.slice(0, 1));
  expect(await screen.findByText(/^There is no other evaluation/)).toBeInTheDocument();
});
