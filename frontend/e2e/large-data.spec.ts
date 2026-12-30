import { expect, type Page, test } from "@playwright/test";

import { serveLargeData, sizes } from "./largeData";
import { openScreen, screens, sidewaysScroll } from "./screens";

/** As in src/api/proposed/audit.ts. */
const AUDIT_PAGE = 10;

/**
 * Writes the numbers in the log of the CI. They are read by a person and fail nothing, because the
 * time of a shared runner changes from one run to the next.
 */
async function report(page: Page, name: string, action: () => Promise<void>) {
  const opened = await page.evaluate(() => performance.now());
  const start = Date.now();
  await action();
  const acted = Date.now() - start;
  const session = await page.context().newCDPSession(page);
  await session.send("HeapProfiler.collectGarbage");
  await session.send("Performance.enable");
  const { metrics } = await session.send("Performance.getMetrics");
  const read = (metric: string) => metrics.find((item) => item.name === metric)?.value ?? NaN;
  console.log(
    `[large data] ${name}: open ${opened.toFixed(0)} ms, action ${String(acted)} ms, ` +
      `heap ${(read("JSHeapUsedSize") / 1e6).toFixed(1)} MB, ${String(read("Nodes"))} nodes`,
  );
}

test.beforeEach(async ({ page }) => {
  await serveLargeData(page);
});

test("a run with 1,000 events shows and filters all of them", async ({ page }) => {
  await openScreen(page, screens.S04);
  const count = String(sizes.events);
  await expect(page.getByText(`${count} of ${count} events`)).toBeVisible();
  await expect(page.getByRole("list", { name: "Events" }).getByRole("listitem")).toHaveCount(
    sizes.events,
  );
  await report(page, "events", async () => {
    await page.getByRole("combobox", { name: "Show" }).selectOption("Run and draft");
    await expect(page.getByText(`2 of ${count} events`)).toBeVisible();
  });
  expect(await sidewaysScroll(page)).toBe(0);
});

test("a graph with 200 records draws all of them", async ({ page }) => {
  await openScreen(page, `${screens.S03}&view=graph`);
  const records = page.locator(".react-flow__node button");
  await expect(records).toHaveCount(sizes.records);
  await report(page, "graph", async () => {
    await records.first().press("Enter");
    await expect(records.first()).toHaveAttribute("aria-pressed", "true");
  });
  expect(await sidewaysScroll(page)).toBe(0);
});

test("a run with 500 calls lists all of them", async ({ page }) => {
  await openScreen(page, screens.S07);
  await report(page, "calls", async () => {
    await expect(page.getByText(/^call_syn_large_/)).toHaveCount(sizes.calls);
  });
  expect(await sidewaysScroll(page)).toBe(0);
});

test("an audit of 500 accesses can be read to the end", async ({ page }) => {
  await openScreen(page, screens.S08);
  await report(page, "audit", async () => {
    const older = page.getByRole("button", { name: "Show older accesses" });
    const shown = (count: number) =>
      page.getByText(`${String(count)} accesses, the newest first`, { exact: false });
    for (let count = AUDIT_PAGE; count < sizes.accesses; count += AUDIT_PAGE) {
      await expect(shown(count)).toBeVisible();
      await older.click();
    }
    await expect(shown(sizes.accesses)).toBeVisible();
  });
  await expect(page.getByText("There are no more.")).toBeVisible();
  expect(await sidewaysScroll(page)).toBe(0);
});
