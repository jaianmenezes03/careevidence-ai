import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations).toEqual([]);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
}

test("two variants are compared, and different inputs are not", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/retrieval");
  const baseline = page.getByRole("region", { name: "Baseline: r0-bm25" });
  await expect(baseline.getByRole("table")).toBeVisible();
  await page.getByLabel("Challenger", { exact: true }).selectOption("r1-dense");
  const challenger = page.getByRole("region", { name: "Challenger: r1-dense" });
  await expect(challenger.getByText("Up 2, from 3")).toBeVisible();
  await expect(challenger.getByText("Not retrieved by r0-bm25").first()).toBeVisible();
  await expectAccessible(page);
  // At every width, a row is whole in sight, without a sideways scroll.
  for (const table of [baseline.getByRole("table"), challenger.getByRole("table")]) {
    const cut = await table.evaluate((element) => {
      const region = element.parentElement;
      return region ? region.scrollWidth > region.clientWidth : true;
    });
    expect(cut).toBe(false);
  }
  await page.screenshot({ path: testInfo.outputPath("retrieval.png"), fullPage: true });

  await page.goto("/ai-lab/retrieval?query=service-date");
  await expect(page.getByText("Not comparable")).toBeVisible();
  await expect(page.getByText(/^(Up|Down) \d/)).toHaveCount(0);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("retrieval-blocked.png"), fullPage: true });
});
