import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { RunSnapshot } from "../../api/proposed/runEvents";
import type { RunUsage, UsageApi } from "../../api/proposed/usage";
import { openApp } from "../../app/testing";
import { recordedStart } from "../../fixtures/runEvents";
import { usageOf } from "../../fixtures/usage";

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const usageFor = (run: Partial<RunSnapshot> = {}) =>
  usageOf({ ...recordedStart, status: "AWAITING_REVIEW", ...run });

function open(answer: RunUsage = usageFor()) {
  const get = vi.fn<UsageApi["get"]>(() => Promise.resolve(answer));
  const app = openApp(`/ai-lab/routing?run=${answer.run_id}`, { fixture: true, usage: { get } });
  return { app, get };
}
const row = async (table: string, name: RegExp) =>
  within(await screen.findByRole("region", { name: table })).getByRole("row", { name });

it("shows a partial total with each kind of cost", async () => {
  open();
  const total = await screen.findByLabelText("Total in USD");
  expect(total).toHaveTextContent(
    "Known so farUSD 0.0031708ActualUSD 0.0008708EstimatedUSD 0.00215Local shareUSD 0.00015",
  );
  expect(screen.getByText("Partial")).toBeInTheDocument();
  expect(screen.getByText(/The cost of 1 call is unknown/)).toBeInTheDocument();
  expect(screen.getByText("7 calls, 6 with a known cost")).toBeInTheDocument();
  expect(screen.getByText("1 record arrived again and was not counted")).toBeInTheDocument();
});

it("shows a retry, a cached call and an unknown cost as they are", async () => {
  open();
  expect(await row("Costs of each component", /^Embedding/)).toHaveTextContent(
    "Embedding2 calls, 1 retryUSD 0.0000128ActualUnknown for 1 call",
  );
  expect(await row("Every call", /call_syn_embedding_2/)).toHaveTextContent(
    "Retry of call_syn_embedding_1",
  );
  const unknown = await row("Every call", /^Embedding call_syn_embedding_1/);
  expect(unknown).toHaveTextContent("Unknown costprovider_timeoutTokens not recorded");
  expect(unknown).not.toHaveTextContent("USD");
  expect(await row("Every call", /call_syn_verifier_2/)).toHaveTextContent("USD 0.00ActualCached");
  // A cost of zero has no bar.
  expect(screen.getAllByTestId("cost-bar")).toHaveLength(5);
});

it("calls the total complete only when the run has ended and every cost is known", async () => {
  open(usageFor({ run_id: "run_syn_fixture_case_05", status: "FINALIZED" }));
  expect(await screen.findByLabelText("Total in USD")).toHaveTextContent(
    "TotalUSD 0.0030208ActualUSD 0.0030208EstimatedNoneLocal shareNone",
  );
  expect(screen.queryByText("Partial")).not.toBeInTheDocument();
});

it("never adds two currencies", async () => {
  open(usageFor({ run_id: "run_syn_fixture_case_08" }));
  expect(await screen.findByLabelText("Total in EUR")).toHaveTextContent("EUR 0.0019");
  expect(screen.getByLabelText("Total in USD")).toHaveTextContent("USD 0.0008708");
  expect(screen.getByText("Different currencies are never added.")).toBeInTheDocument();
});

it("does not take a run without calls, or without a known cost, for a free one", async () => {
  open(usageFor({ run_id: "run_syn_fixture_case_06", status: "FAILED" }));
  expect(await screen.findByText(/No call to a model is recorded/)).toBeInTheDocument();
  expect(screen.queryByText(/USD/)).not.toBeInTheDocument();
});

it("says so when no cost is known", async () => {
  const usage = usageFor();
  const events = usage.events.filter((event) => event.cost.basis === "unknown");
  open({ ...usage, events, totals: [] });
  expect(await screen.findByText("No call has a known cost.")).toBeInTheDocument();
  expect(screen.queryByText(/USD/)).not.toBeInTheDocument();
});

it("asks again only while the run works", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { get } = open(usageFor({ run_id: "run_syn_fixture_case_03", status: "RUNNING" }));
  await screen.findByLabelText("Total in USD");
  get.mockResolvedValue(usageFor({ run_id: "run_syn_fixture_case_03", status: "CANCELLED" }));
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(get).toHaveBeenCalledTimes(2);
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(get).toHaveBeenCalledTimes(2);
});

it("takes the cost away when the access ends", async () => {
  const { app, get } = open();
  await screen.findByLabelText("Total in USD");
  get.mockRejectedValue(new ApiError("not-found"));
  await act(() => app.client.refetchQueries());
  expect(await screen.findByRole("alert")).toHaveTextContent("No access");
  expect(screen.queryByText(/USD/)).not.toBeInTheDocument();
});

it("asks for a run, and leads back to it", async () => {
  openApp("/ai-lab/routing", { fixture: true, usage: { get: vi.fn() } });
  expect(screen.getByText("No run selected")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("link", { name: "Go to Live execution" }));
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Live execution");
});
