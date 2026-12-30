import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations).toEqual([]);
}

async function expectNoOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
}

test("the events of a run lead to its evidence with the keyboard", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/runs/run_syn_fixture_review");
  await expect(page.getByRole("status")).toHaveText("Awaiting review");
  await page.getByLabel("Show").selectOption("Requirements");
  await expect(page.getByRole("list", { name: "Events" }).getByRole("listitem")).toHaveCount(6);
  await expectAccessible(page);
  await expectNoOverflow(page);
  await page.screenshot({ path: testInfo.outputPath("run.png"), fullPage: true });

  await page.getByRole("link", { name: "service-date" }).press("Enter");
  await expect(page.getByRole("button", { name: /^service-date/ })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  await expect(page.getByText("Page 1, row 4, column 2")).toBeVisible();
});

test("a running run shows its updates as they happen", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/runs/run_syn_fixture_case_03");
  await expect(page.getByRole("status")).toHaveText("Running");
  await expect(page.getByText("Updates appear here as they happen.")).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("live.png"), fullPage: true });
});

test("a running run says how often the page checks for updates", async ({ page }, testInfo) => {
  // As a server without live events, so only the checks are left.
  await page.addInitScript(() => {
    const original = window.fetch.bind(window);
    window.fetch = (input, init) =>
      new Headers(init?.headers).get("Accept") === "text/event-stream"
        ? Promise.resolve(new Response(null, { status: 404 }))
        : original(input, init);
  });
  await page.goto("/ai-lab/runs/run_syn_fixture_case_03");
  await expect(page.getByRole("status")).toHaveText("Running");
  await expect(page.getByText("every 5 seconds")).toBeVisible();
  // The page asks again by itself.
  await page.waitForResponse((response) =>
    response.url().endsWith("/v1/runs/run_syn_fixture_case_03"),
  );
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("polling.png"), fullPage: true });
});

test("an unknown run with a long ID is refused and fits the page width", async ({ page }) => {
  await page.goto("/ai-lab/runs/record_syn_with_a_long_identifier_0123456789");
  await expect(page.getByRole("alert")).toContainText("No access");
  await expectNoOverflow(page);
  await expectAccessible(page);
});

test("the tasks share one scale of time and filter the events", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/runs/run_syn_fixture_review");
  const box = async (id: string) => {
    const found = await page.getByTestId(`span-${id}`).boundingBox();
    if (!found) throw new Error(`No span ${id}`);
    return { left: found.x, right: found.x + found.width };
  };
  await expect(page.getByTestId("span-run-1")).toBeVisible();
  const [run, first, second, verification] = await Promise.all(
    ["run-1", "retrieval-1", "retrieval-2", "verification-1"].map(box),
  );
  if (!run || !first || !second || !verification) throw new Error("Missing spans");
  expect(first.right).toBeLessThan(second.left);
  // These two ran at the same time.
  expect(verification.left).toBeLessThan(second.right);
  expect(verification.right).toBeLessThanOrEqual(run.right);

  await page.getByText("Times of each attempt").press("Enter");
  const rows = page.getByRole("table").getByRole("row");
  await expect(rows).toHaveCount(7);
  // The times stay on one line, so the rows do not get tall on a narrow screen.
  expect((await rows.nth(1).boundingBox())?.height).toBeLessThan(60);
  await page.getByRole("button", { name: /^retrieval/ }).press("Enter");
  await expect(page.getByRole("list", { name: "Events" }).getByRole("listitem")).toHaveCount(5);
  await expectNoOverflow(page);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("timeline.png"), fullPage: true });
});

test("a run is cancelled with the keyboard, from its case and back", async ({ page }, testInfo) => {
  await page.goto("/cases?case=case_syn_fixture_03");
  await page.getByRole("link", { name: "Open live execution" }).press("Enter");
  const cancel = page.getByRole("button", { name: "Cancel run" });
  await cancel.press("Enter");
  const dialog = page.getByRole("alertdialog", { name: "Cancel this run?" });
  await expect(dialog.getByRole("button", { name: "Keep running" })).toBeFocused();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("cancel-run.png") });
  await page.keyboard.press("Escape");
  await expect(cancel).toBeFocused();

  await cancel.press("Enter");
  await dialog.getByRole("button", { name: "Cancel run" }).press("Enter");
  // Requested first, and cancelled only when the server says so.
  await expect(page.getByRole("status")).toHaveText("RunningCancel requested");
  await expect(page.getByText("The cancel request was accepted")).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath("cancel-requested.png"), fullPage: true });
  // Well before the next check of the page, so this came with the live events.
  await expect(page.getByRole("status")).toHaveText("Cancelled", { timeout: 10_000 });
  await expectNoOverflow(page);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("cancelled.png"), fullPage: true });

  await page.getByRole("link", { name: "case_syn_fixture_03" }).press("Enter");
  const progress = page.getByRole("region", { name: "Progress" });
  await expect(progress.getByText("Cancelled")).toBeVisible();
});

test("a recorded run plays, pauses, steps and resets without a request", async ({
  page,
}, testInfo) => {
  // Without motion, the events still move forward.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/ai-lab/runs");
  await page.getByRole("link", { name: "Open the recorded simulation" }).press("Enter");
  await expect(page.getByText("Recorded simulation", { exact: true })).toBeVisible();
  const requests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/v1/")) requests.push(request.url());
  });

  await page.getByRole("button", { name: "Step" }).press("Enter");
  await expect(page.getByRole("button", { name: "Step" })).toBeFocused();
  await expect(page.getByText(/^Event 1 of/)).toBeVisible();
  await page.getByRole("button", { name: "Play" }).press("Enter");
  await expect(page.getByRole("list", { name: "Tasks" })).toContainText("Succeeded");
  await page.getByRole("button", { name: "Pause" }).press("Enter");
  await expect(page.getByRole("button", { name: "Play" })).toBeFocused();
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
  await expectNoOverflow(page);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("replay-paused.png"), fullPage: true });

  await page.getByRole("button", { name: "Play" }).press("Enter");
  await expect(page.getByRole("status")).toHaveText("Awaiting review", { timeout: 15_000 });
  await expect(page.getByRole("button", { name: "Play" })).toHaveAttribute("aria-disabled", "true");
  await expectNoOverflow(page);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("replay-ended.png"), fullPage: true });

  await page.getByRole("button", { name: "Reset" }).press("Enter");
  await expect(page.getByText("Before the first event")).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("replay-start.png"), fullPage: true });
  expect(requests).toEqual([]);
});

test("a run leads to its cost, component by component", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/runs/run_syn_fixture_review");
  await page.getByRole("link", { name: "Cost of this run" }).press("Enter");
  await expect(page.getByLabel("Total in USD")).toBeVisible();
  await expect(page.getByTestId("cost-bar")).toHaveCount(5);
  // At every width, a table is whole in sight, without a sideways scroll.
  for (const table of await page.getByRole("table").all()) {
    const isCut = await table.evaluate((element) => {
      const region = element.parentElement;
      return region ? region.scrollWidth > region.clientWidth : true;
    });
    expect(isCut).toBe(false);
  }
  await expectAccessible(page);
  await expectNoOverflow(page);
  await page.screenshot({ path: testInfo.outputPath("cost.png"), fullPage: true });
});

test("a run leads to its permissions, which nothing can change", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/runs/run_syn_fixture_review");
  await page.getByRole("link", { name: "Permissions of this run" }).press("Enter");
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "Tools of the run",
    "Only a person",
    "Always blocked",
    "Review gate",
    "Audit of the run",
  ]);
  await expect(page.getByText("This draft cannot be marked as reviewed yet:")).toBeVisible();
  // Reads the next page. Nothing else on the screen is a button.
  const older = page.getByRole("main").getByRole("button");
  await expect(older).toHaveText(["Show older accesses"]);
  await older.press("Enter");
  await expect(page.getByText("12 accesses, the newest first. There are no more.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Audit of the run" })).toBeFocused();
  for (const name of ["Tools and their permission", "Recorded accesses"]) {
    const isCut = await page
      .getByRole("region", { name })
      .evaluate((region) => region.scrollWidth > region.clientWidth);
    expect(isCut).toBe(false);
  }
  await expectAccessible(page);
  await expectNoOverflow(page);
  await page.screenshot({ path: testInfo.outputPath("permissions.png"), fullPage: true });

  // The decision is taken beside the sources, never here.
  await page.getByRole("link", { name: "Open the evidence review" }).press("Enter");
  await expect(page).toHaveURL("/cases/case_syn_fixture_01/evidence?run=run_syn_fixture_review");
  await expect(page.getByRole("button", { name: "Reject draft" })).toBeVisible();
});
