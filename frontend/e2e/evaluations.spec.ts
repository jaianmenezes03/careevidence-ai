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

/** At every width, a table is whole in sight, without a sideways scroll. */
async function expectWholeTables(page: Page) {
  for (const table of await page.getByRole("table").all()) {
    const cut = await table.evaluate((element) => {
      const region = element.parentElement;
      return region ? region.scrollWidth > region.clientWidth : true;
    });
    expect(cut).toBe(false);
  }
}

test("the list leads to a decision and to the gate that failed", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/evaluations");
  await expect(page.getByRole("table")).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("evaluations.png"), fullPage: true });

  await page.getByRole("link", { name: "candidate_late_context" }).press("Enter");
  await expect(page.getByText(/so this candidate is refused/)).toBeVisible();
  await expectWholeTables(page);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("decision.png"), fullPage: true });

  await page.getByLabel("Gate status").selectOption("Failed");
  await expect(page.getByText("1 of 15 gates")).toBeVisible();
  await expect(page.getByText(/Below the best score/)).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("decision-failed.png"), fullPage: true });
});

test("a decision leads to its comparison with a baseline", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/evaluations?evaluation=eval_syn_fixture_late_context");
  await page.getByRole("link", { name: "Compare with another candidate" }).press("Enter");
  await expect(page.getByText(/^Choose the baseline/)).toBeVisible();
  await expectAccessible(page);

  await page.getByLabel("Baseline").selectOption("eval_syn_fixture_clean");
  await expect(page.getByTestId("interval")).toHaveCount(4);
  await expectWholeTables(page);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("comparison.png"), fullPage: true });
});

test("a failed check leads to the case that lowered the score", async ({ page }, testInfo) => {
  await page.goto("/ai-lab/evaluations?evaluation=eval_syn_fixture_partial&gates=fail");
  await page.getByRole("link", { name: "Failures of schema.validity" }).press("Enter");
  await expect(page.getByText("1 of 6 failures")).toBeVisible();

  await page.getByLabel("Metric").selectOption("");
  await expect(page.getByText("6 of 6 failures")).toBeVisible();
  await expectWholeTables(page);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("failures.png"), fullPage: true });

  await page.getByRole("button", { name: /retrieval\.recall_at_k$/ }).press("Enter");
  await expect(page.getByText("0.5, which is 1 of 2")).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("failure-details.png") });
});
