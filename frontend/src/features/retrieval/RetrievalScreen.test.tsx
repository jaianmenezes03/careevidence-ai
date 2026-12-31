import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { RetrievalApi, RetrievalResult } from "../../api/proposed/retrieval";
import { openApp } from "../../app/testing";
import { findRetrievalResult, retrievalOptions } from "../../fixtures/retrieval";

const base = "/ai-lab/retrieval";

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});

const fixtureApi: RetrievalApi = {
  options: () => Promise.resolve(retrievalOptions),
  result: ({ caseId, queryId, variant }) => {
    const result = findRetrievalResult(caseId, queryId, variant);
    return result ? Promise.resolve(result) : Promise.reject(new ApiError("not-found"));
  },
};
const open = (path = base, api: Partial<RetrievalApi> = {}) =>
  openApp(path, { retrieval: { ...fixtureApi, ...api }, fixture: true });
const list = async (name: string) => within(await screen.findByRole("region", { name }));
const rows = async (name: string) => (await list(name)).getAllByRole("row").slice(1);

it("compares the first and the last variant at first", async () => {
  open();
  const baseline = await rows("Baseline: r0-bm25");
  const challenger = await rows("Challenger: r2-hybrid");
  expect(baseline.map((row) => row.textContent.slice(0, 1))).toEqual(["1", "2", "3", "4"]);
  expect(challenger).toHaveLength(6);
  expect(challenger[0]).toHaveTextContent(/^1Same rankIntake note/);
  expect(challenger[1]).toHaveTextContent(/^2Up 1, from 3Referral form/);
  expect(screen.getByText("4 in both lists, 0 only in r0-bm25, 2 only in r2-hybrid")).toBeVisible();
  expect(document.title).toBe("Retrieval laboratory | CareEvidence AI");
});

it("says that a passage was not retrieved, without a change of rank", async () => {
  open(`${base}?baseline=r0-bm25&challenger=r1-dense`);
  const baseline = await rows("Baseline: r0-bm25");
  const challenger = await rows("Challenger: r1-dense");
  expect(challenger[0]).toHaveTextContent(/^1Up 2, from 3Referral form/);
  expect(challenger[1]).toHaveTextContent(/^2Down 1, from 1Intake note/);
  expect(challenger[2]).toHaveTextContent(/^3Not retrieved by r0-bm25Service request/);
  expect(challenger[3]).toHaveTextContent(/^4Same rankReferral form/);
  // A source without a title shows its ID.
  expect(baseline[1]).toHaveTextContent(/^2Not retrieved by r1-densedoc_syn_fixture_message/);
  expect(baseline[2]).toHaveTextContent(/^3Referral form/);
});

it("blocks the comparison of different inputs, and says why", async () => {
  open(`${base}?query=service-date`);
  expect(await screen.findByText("Not comparable")).toBeInTheDocument();
  expect(
    screen.getByText("Index version: fixture-index-1 in r0-bm25, fixture-index-2 in r2-hybrid"),
  ).toBeInTheDocument();
  expect(await rows("Challenger: r2-hybrid")).toHaveLength(3);
  expect(screen.queryByText(/from \d|Same rank|Not retrieved|in both lists/)).toBeNull();
});

it("never shows a score that is missing as zero", async () => {
  open(base, {
    result: async (request) => {
      const result: RetrievalResult = await fixtureApi.result(request);
      return { ...result, candidates: result.candidates.map((item) => ({ ...item, score: null })) };
    },
  });
  const [first] = await rows("Baseline: r0-bm25");
  expect(first).toHaveTextContent("Fusion score (RRF): not recorded");
  expect(screen.queryByText(/0\.0/)).toBeNull();
});

it("says that a variant retrieved nothing", async () => {
  open(`${base}?case=case_syn_fixture_02`);
  expect(
    (await list("Baseline: r0-bm25")).getByText("This variant retrieved no passage."),
  ).toBeInTheDocument();
  expect(await rows("Challenger: r2-hybrid")).toHaveLength(1);
});

it("keeps the choice in the address, and a new case starts with its own query", async () => {
  const router = open(`${base}?query=service-date`);
  await userEvent.selectOptions(await screen.findByLabelText("Challenger"), "r1-dense");
  expect(router.state.location.search).toBe("?query=service-date&challenger=r1-dense");
  await userEvent.selectOptions(screen.getByLabelText("Case"), "case_syn_fixture_02");
  expect(router.state.location.search).toBe("?challenger=r1-dense&case=case_syn_fixture_02");
  expect(screen.getByLabelText("Query")).toHaveDisplayValue("Is there an earlier imaging report?");
});

it("does not compare a variant with itself", async () => {
  open(`${base}?baseline=r1-dense&challenger=r1-dense`);
  expect(await screen.findByText(/^Choose two different variants/)).toBeInTheDocument();
  expect(screen.queryByRole("table")).toBeNull();
});

it.each(["case=invented", "query=invented", "query=", "baseline=invented", "challenger=invented"])(
  "asks nothing of the API for %s, and never shows another comparison instead",
  async (search) => {
    const result = vi.fn<RetrievalApi["result"]>((request) => fixtureApi.result(request));
    open(`${base}?${search}`, { result });
    expect(await screen.findByText(/not in the list/)).toBeInTheDocument();
    expect(result).not.toHaveBeenCalled();
  },
);

it("shows no list when one of the two results fails", async () => {
  open(base, {
    result: (request) =>
      request.variant === "r2-hybrid"
        ? Promise.reject(new ApiError("unavailable"))
        : fixtureApi.result(request),
  });
  expect(await screen.findByText(/Could not load the result of r2-hybrid/)).toBeInTheDocument();
  expect(screen.queryByRole("table")).toBeNull();
});

it("hides the lists when the access ends", async () => {
  const result = vi.fn<RetrievalApi["result"]>((request) => fixtureApi.result(request));
  const { client } = open(base, { result });
  await rows("Baseline: r0-bm25");
  result.mockRejectedValue(new ApiError("not-found"));
  await client.invalidateQueries();
  expect(await screen.findByText("No access")).toBeInTheDocument();
  expect(screen.queryByRole("table")).toBeNull();
});

it("says that there is nothing to compare", async () => {
  open(base, { options: () => Promise.resolve({ cases: [], variants: [] }) });
  expect(await screen.findByText(/nothing to compare/)).toBeInTheDocument();
});
