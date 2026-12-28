import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Badge } from "./Badge";
import { Button } from "./Button";
import { Drawer } from "./Drawer";
import { Table, TableCell, TableHeader, TableRow } from "./Table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./Tabs";

describe("Button", () => {
  it("runs once per key press and does not submit forms by default", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Start run</Button>);
    await user.tab();
    expect(screen.getByRole("button", { name: "Start run" })).toHaveFocus();
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    expect(onClick).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button")).toHaveAttribute("type", "button");
  });

  it("does nothing while disabled", async () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Start run
      </Button>,
    );
    await userEvent.click(screen.getByRole("button"));
    expect(onClick).not.toHaveBeenCalled();
  });
});

describe("Badge", () => {
  it("states the status in text and hides the icon from screen readers", () => {
    const { container } = render(<Badge tone="danger">Contradictory</Badge>);
    expect(screen.getByText("Contradictory")).toBeVisible();
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });
});

describe("Table", () => {
  it("is a labeled region that the keyboard can reach and scroll", async () => {
    render(
      <Table label="Cases">
        <thead>
          <TableRow>
            <TableHeader>Case</TableHeader>
          </TableRow>
        </thead>
        <tbody>
          <TableRow>
            <TableCell>case_syn_01</TableCell>
          </TableRow>
        </tbody>
      </Table>,
    );
    await userEvent.tab();
    expect(screen.getByRole("region", { name: "Cases" })).toHaveFocus();
    expect(screen.getByRole("columnheader", { name: "Case" })).toHaveAttribute("scope", "col");
  });
});

describe("Tabs", () => {
  it("moves with the arrow keys and shows only the active panel", async () => {
    const user = userEvent.setup();
    render(
      <Tabs defaultValue="run">
        <TabsList label="Run views">
          <TabsTrigger value="run">Run</TabsTrigger>
          <TabsTrigger value="events">Events</TabsTrigger>
        </TabsList>
        <TabsContent value="run">Run panel</TabsContent>
        <TabsContent value="events">Events panel</TabsContent>
      </Tabs>,
    );
    await user.tab();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Events" })).toHaveFocus();
    expect(screen.getByRole("tabpanel")).toHaveTextContent("Events panel");
    expect(screen.queryByText("Run panel")).not.toBeInTheDocument();
  });
});

describe("Drawer", () => {
  it("traps focus, closes with Escape and returns focus to its trigger", async () => {
    const user = userEvent.setup();
    render(
      <Drawer trigger={<Button>Details</Button>} title="Case details" description="Synthetic case">
        <Button>Inside</Button>
      </Drawer>,
    );
    const trigger = screen.getByRole("button", { name: "Details" });
    await user.click(trigger);
    const dialog = screen.getByRole("dialog", { name: "Case details" });
    expect(dialog).toHaveAccessibleDescription("Synthetic case");
    for (let press = 0; press < 4; press += 1) {
      await user.tab();
      expect(dialog).toContainElement(document.activeElement as HTMLElement);
    }
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });
});
