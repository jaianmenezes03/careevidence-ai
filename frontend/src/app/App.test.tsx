import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import screensContract from "../../../docs/frontend/handoff/contracts/screens.yaml?raw";
import { navigation } from "./screens";
import { openApp as open } from "./testing";

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});

afterEach(() => {
  vi.restoreAllMocks();
});

it("labels the workspace as synthetic", () => {
  open("/cases");
  expect(screen.getByRole("banner")).toHaveTextContent("CareEvidence AI");
  expect(screen.getByText(/synthetic workspace/i)).toBeInTheDocument();
  expect(screen.queryByRole("note")).not.toBeInTheDocument();
});

it("says so when the data comes from fixtures", () => {
  open("/cases", { fixture: true });
  expect(screen.getByRole("note")).toHaveTextContent(/fixture data/i);
});

describe("routes", () => {
  it("cover every screen of the design contract, with the same group, title and path", () => {
    const expected = [
      ...screensContract.matchAll(/title: (.+)\r?\n\s+route: "([^"?]+)[^"]*"\r?\n\s+group: (.+)/g),
    ].map(([, title, path, group]) => [title?.trim(), path, group?.trim()]);
    const actual = navigation.flatMap(({ label, screens }) =>
      screens.map(({ title, path }) => [title, path, label]),
    );
    expect(expected).toHaveLength(8);
    expect(actual).toEqual(expected);
  });

  it.each(
    navigation.flatMap(({ label, screens, extraScreens = [] }) =>
      [...screens, ...extraScreens].flatMap(({ unavailable, ...item }) =>
        unavailable ? [{ ...item, unavailable, label }] : [],
      ),
    ),
  )("open $path and say why it is unavailable", ({ path, title, unavailable, label }) => {
    open(path.replace(/:\w+/, "record_syn_1"));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(title);
    expect(screen.getByText("Not available in this profile")).toBeInTheDocument();
    expect(screen.getByText(unavailable)).toBeInTheDocument();
    expect(document.title).toBe(`${title} | CareEvidence AI`);
    const main = screen.getByRole("navigation", { name: "Main" });
    expect(within(main).getByRole("link", { current: true })).toHaveTextContent(label);
  });

  it.each(navigation)("ask for a case or run, or open a screen, on $landing", ({ landing }) => {
    open(landing);
    expect(screen.queryByText("Page not found")).not.toBeInTheDocument();
  });

  it("send the root address to Cases", () => {
    expect(open("/").state.location.pathname).toBe("/cases");
  });

  it("explain an unknown address and keep the navigation", () => {
    open("/nothing-here");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Page not found");
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });
});

it("shows the case in the breadcrumb, with a way back", () => {
  open("/cases/case_syn_1/evidence?run=run_syn_1");
  const breadcrumb = within(screen.getByRole("navigation", { name: "Breadcrumb" }));
  expect(breadcrumb.getByRole("link", { name: "Cases" })).toHaveAttribute("href", "/cases");
  expect(breadcrumb.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "Cases",
    "case_syn_1",
    "Evidence review",
  ]);
});

it("moves focus to the content after a navigation, but not on the first load", async () => {
  open("/cases");
  expect(document.body).toHaveFocus();
  const main = screen.getByRole("navigation", { name: "Main" });
  await userEvent.click(within(main).getByRole("link", { name: "AI Lab" }));
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Live execution");
  expect(screen.getByRole("main")).toHaveFocus();
});

it("moves focus before the new screen can be used, so it never takes it from a button", async () => {
  let focused: Element | null = null;
  const Target = () => {
    // Runs after the new screen is in the page, and before any effect of the shell.
    useEffect(() => {
      focused = document.activeElement;
    }, []);
    return <p>Target</p>;
  };
  const router = open("/cases", {
    screens: [
      { path: "/cases", element: <p>Start</p> },
      { path: "/target", element: <Target /> },
    ],
  });
  await act(() => router.navigate("/target"));
  expect(screen.getByText("Target")).toBeInTheDocument();
  expect(focused).toBe(screen.getByRole("main"));
});

describe("mobile menu", () => {
  it("closes after a choice and moves focus to the new screen", async () => {
    const router = open("/cases");
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    const menu = within(screen.getByRole("dialog", { name: "Menu" }));
    await userEvent.click(menu.getByRole("link", { name: "Governance" }));
    expect(router.state.location.pathname).toBe("/governance/permissions");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await vi.waitFor(() => {
      expect(screen.getByRole("main")).toHaveFocus();
    });
  });

  it("returns focus to its button when closed without a choice", async () => {
    open("/cases");
    const button = screen.getByRole("button", { name: "Menu" });
    await userEvent.click(button);
    await userEvent.keyboard("{Escape}");
    await vi.waitFor(() => {
      expect(button).toHaveFocus();
    });
  });
});

it("contains a screen failure: no details, and the navigation still works", async () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const Broken = () => {
    throw new Error("patient_syn_secret");
  };
  open("/cases", { screens: [{ path: "/cases", element: <Broken /> }] });
  expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
  expect(document.body).not.toHaveTextContent("patient_syn_secret");
  const main = screen.getByRole("navigation", { name: "Main" });
  await userEvent.click(within(main).getByRole("link", { name: "Knowledge" }));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Evidence map");
});
