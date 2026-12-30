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
