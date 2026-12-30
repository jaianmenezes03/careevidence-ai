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

test("the list leads to a decision and to the gate that failed", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/evaluations");
  await expect(page.getByRole("table")).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("evaluations.png"), fullPage: true });

  await page.getByRole("link", { name: "candidate_late_context" }).press("Enter");
  await expect(page.getByText(/so this candidate is refused/)).toBeVisible();
  // At every width, a check is whole in sight, without a sideways scroll.
  for (const table of await page.getByRole("table").all()) {
    const cut = await table.evaluate((element) => {
      const region = element.parentElement;
      return region ? region.scrollWidth > region.clientWidth : true;
    });
    expect(cut).toBe(false);
  }
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("decision.png"), fullPage: true });

  await page.getByLabel("Gate status").selectOption("Failed");
  await expect(page.getByText("1 of 15 gates")).toBeVisible();
  await expect(page.getByText(/Below the best score/)).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("decision-failed.png"), fullPage: true });
});
