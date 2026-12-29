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

test("a running run says how often the page checks for updates", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/runs/run_syn_fixture_case_03");
  await expect(page.getByRole("status")).toHaveText("Running");
  await expect(page.getByText("every 5 seconds")).toBeVisible();
  // The page asks again by itself.
  await page.waitForResponse((response) =>
    response.url().endsWith("/v1/runs/run_syn_fixture_case_03"),
  );
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("running.png"), fullPage: true });
});

test("an unknown run with a long ID is refused and fits the page width", async ({ page }) => {
  await page.goto("/ai-lab/runs/record_syn_with_a_long_identifier_0123456789");
  await expect(page.getByRole("alert")).toContainText("No access");
  await expectNoOverflow(page);
  await expectAccessible(page);
});
