import { focusManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { AuditApi, AuditPage } from "../../api/audit";
import { openApp } from "../../app/testing";
import { auditPageOf } from "../../fixtures/audit";
import { permissionsOf } from "../../fixtures/permissions";
import { recordedStart } from "../../fixtures/runEvents";

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});

const pageOf: AuditApi["list"] = (_runId, filter, after) =>
  Promise.resolve(
    auditPageOf(
      recordedStart,
      new URLSearchParams({ limit: "10", ...filter, ...(after === null ? {} : { after }) }),
    ),
  );

function open(answer: AuditApi["list"] = pageOf, search = "") {
  const list = vi.fn(answer);
  const app = openApp(`/governance/permissions?run=${recordedStart.run_id}${search}`, {
    fixture: true,
    audit: { list },
    permissions: { get: () => Promise.resolve(permissionsOf(recordedStart)) },
  });
  return { app, list };
}
const audit = async () => within(await screen.findByRole("region", { name: "Audit of the run" }));
const rows = async () =>
  within(await screen.findByRole("region", { name: "Recorded accesses" }))
    .getAllByRole("row")
    .slice(1);
const pageWith = (values: object): AuditPage => {
  const page = auditPageOf(recordedStart, new URLSearchParams({ limit: "1" }));
  return {
    ...page,
    items: page.items.map((item) => ({ ...item, ...values })),
    next_after: null,
  };
};

it("tells allowed, denied and invalid apart, with who, what, when and the request", async () => {
  open();
  const visible = await rows();
  expect(visible[0]).toHaveTextContent(
    "Read a citationev_syn_fixture_policyBy actor_syn_fixture_reviewerAllowedJan 19, 2026, 10:28:40.0 AM UTCRequest req_syn_12",
  );
  expect(visible[2]).toHaveTextContent("Invalid record");
  expect(visible[2]).not.toHaveTextContent("Denied");
  expect(visible[7]).toHaveTextContent(
    "By actor_syn_fixture_otherDeniedThe patient is not assigned to this person",
  );
});

it("says that the list is partial until the last page, and keeps the focus", async () => {
  open();
  const view = await audit();
  expect(await view.findByText(/^10 accesses.*older ones that are not shown/)).toBeInTheDocument();
  await userEvent.click(view.getByRole("button", { name: "Show older accesses" }));
  expect(await view.findByText(/^12 accesses.*There are no more/)).toBeInTheDocument();
  expect(await rows()).toHaveLength(12);
  expect(view.queryByRole("button")).not.toBeInTheDocument();
  expect(view.getByRole("heading")).toHaveFocus();
});

it("keeps the filters in the address and asks the server for them", async () => {
  const { app, list } = open();
  await rows();
  await userEvent.selectOptions(screen.getByLabelText("Outcome"), "Denied");
  expect(app.state.location.search).toBe(`?run=${recordedStart.run_id}&outcome=denied`);
  expect(await screen.findByText(/^1 access,/)).toBeInTheDocument();
  expect(list).toHaveBeenLastCalledWith(
    recordedStart.run_id,
    { outcome: "denied" },
    null,
    expect.anything(),
  );
  expect(screen.getByLabelText("Outcome")).toHaveFocus();
  await userEvent.selectOptions(screen.getByLabelText("Action"), "Read an original document");
  expect(await screen.findByText("No recorded access fits these filters.")).toBeInTheDocument();
});

it("ignores a filter in the address that cannot be one", async () => {
  const { list } = open(pageOf, "&outcome=maybe&action=two%20words");
  await rows();
  expect(list).toHaveBeenCalledWith(recordedStart.run_id, {}, null, expect.anything());
  expect(screen.getByLabelText("Outcome")).toHaveDisplayValue("Every outcome");
});

it("shows a new action as it is, and offers it as a filter", async () => {
  open(() => Promise.resolve(pageWith({ action: "tool.new_call", reason: "new_reason" })));
  const [row] = await rows();
  expect(row).toHaveTextContent("tool.new_call");
  expect(row).toHaveTextContent("new_reason");
  expect(screen.getByRole("option", { name: "tool.new_call" })).toBeInTheDocument();
});

it("does not read the audit again by itself, because each reading is recorded", async () => {
  const { list } = open();
  await rows();
  act(() => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
  });
  await screen.findByText("Always blocked");
  expect(list).toHaveBeenCalledTimes(1);
  focusManager.setFocused(undefined);
});

it("says when a request ID cannot be shown", async () => {
  open(() => Promise.resolve(pageWith({ correlation_id: null })));
  expect((await rows())[0]).toHaveTextContent("The request ID cannot be shown");
});

it("does not take an empty audit for a proof that nobody read", async () => {
  open((run_id) => Promise.resolve({ run_id, items: [], next_after: null }));
  expect(await screen.findByText(/does not prove that nobody read it/)).toBeInTheDocument();
});

it("keeps what it has when an older page fails", async () => {
  const { list } = open();
  await rows();
  list.mockRejectedValueOnce(new ApiError("unavailable"));
  await userEvent.click(screen.getByRole("button", { name: "Show older accesses" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("May be outdated");
  expect(await rows()).toHaveLength(10);
  expect(screen.getByRole("button", { name: "Show older accesses" })).toBeInTheDocument();
});

it("takes the events away when the access ends", async () => {
  const { app, list } = open();
  await rows();
  list.mockRejectedValue(new ApiError("not-found"));
  await act(() => app.client.refetchQueries());
  expect(await screen.findByRole("alert")).toHaveTextContent("No access");
  expect(screen.queryByText("ev_syn_fixture_policy")).not.toBeInTheDocument();
});
