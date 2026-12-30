import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { PermissionsApi, RunPermissions } from "../../api/permissions";
import { openApp } from "../../app/testing";
import { permissionsOf } from "../../fixtures/permissions";
import { recordedStart } from "../../fixtures/runEvents";

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});

const permissions = permissionsOf(recordedStart);
const ADDRESS = `/governance/permissions?run=${recordedStart.run_id}`;

function open(values: Partial<RunPermissions> = {}) {
  const get = vi.fn<PermissionsApi["get"]>(() => Promise.resolve({ ...permissions, ...values }));
  return { app: openApp(ADDRESS, { fixture: true, permissions: { get } }), get };
}
const tools = async () =>
  within(await screen.findByRole("region", { name: "Tools and their permission" }));
const items = (name: string) =>
  within(screen.getByRole("list", { name }))
    .getAllByRole("listitem")
    .map((item) => item.textContent);

it("tells allowed reads, decisions of a person and blocked actions apart", async () => {
  open();
  const table = await tools();
  expect(table.getByRole("row", { name: /get_patient_context/ })).toHaveTextContent(
    "Allowed, read onlyEach call: up to 100 records, 64 KiB and 10 seconds",
  );
  const denied = table.getByRole("row", { name: /get_aggregate_metrics/ });
  expect(denied).toHaveTextContent("DeniedThis server does not offer it");
  expect(denied).not.toHaveTextContent("Allowed");
  expect(items("Only a person")).toContain("Mark a draft as reviewed");
  expect(items("Always blocked")).toContain("Make a clinical decision");
  expect(screen.getByText("Reviewer")).toBeInTheDocument();
});

it("has no control that could change a permission", async () => {
  open();
  await tools();
  const main = within(screen.getByRole("main"));
  // The filters of the audit only choose what is read.
  const audit = screen.getByRole("region", { name: "Audit of the run" });
  for (const role of ["button", "checkbox", "switch", "radio", "combobox", "textbox"]) {
    const controls = main.queryAllByRole(role).filter((control) => !audit.contains(control));
    expect(controls).toHaveLength(0);
  }
  expect(main.queryByText(/autonomy/i)).not.toBeInTheDocument();
});

it("shows a new code as it is, and says when a denial has no reason", async () => {
  const [first, second, ...rest] = permissions.tools;
  if (!first || !second) throw new Error("Missing fixture");
  open({
    roles: ["new_role"],
    tools: [
      { ...first, state: "denied", denied_reason: "new_reason" },
      { ...second, state: "denied", denied_reason: null },
      ...rest,
    ],
    always_blocked: ["new_block"],
  });
  const table = await tools();
  expect(table.getByRole("row", { name: /get_patient_context/ })).toHaveTextContent("new_reason");
  expect(table.getByRole("row", { name: /get_policy_requirements/ })).toHaveTextContent(
    "The server gave no reason",
  );
  expect(screen.getByText("new_role")).toBeInTheDocument();
  expect(items("Always blocked")).toEqual(["new_block"]);
});

it("never takes an empty list for a permission", async () => {
  open({ roles: [], tools: [], human_only: [], always_blocked: [] });
  expect(await screen.findByText(/the run may use none/)).toBeInTheDocument();
  expect(screen.getAllByText(/does not mean that something is allowed/)).toHaveLength(2);
  // "Allowed" is only a choice in the filter of the audit.
  expect(screen.queryByText(/Allowed/, { ignore: "option" })).not.toBeInTheDocument();
});

it("takes the permissions away when the access ends", async () => {
  const { app, get } = open();
  await tools();
  get.mockRejectedValue(new ApiError("not-found"));
  await act(() => app.client.refetchQueries());
  expect(await screen.findByRole("alert")).toHaveTextContent("No access");
  expect(screen.queryByText("get_patient_context")).not.toBeInTheDocument();
  expect(screen.queryByText("Always blocked")).not.toBeInTheDocument();
});

it("asks for a run", async () => {
  openApp("/governance/permissions", { fixture: true, permissions: { get: vi.fn() } });
  expect(screen.getByText("No run selected")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("link", { name: "Go to Cases" }));
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Evidence inbox");
});

it("shows the permissions in the live build, and says that it has no draft", async () => {
  openApp(ADDRESS, { permissions: { get: () => Promise.resolve(permissions) } });
  await tools();
  expect(screen.getByText(/does not provide drafts yet/)).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Audit of the run" })).toBeInTheDocument();
});
