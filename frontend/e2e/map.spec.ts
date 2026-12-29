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

test("the map leads from the review to an exact citation with the keyboard", async ({
  page,
}, testInfo) => {
  await page.goto("/cases/case_syn_fixture_01/evidence?run=run_syn_fixture_review");
  await page.getByRole("link", { name: "Open evidence map" }).press("Enter");
  const table = page.getByRole("table");
  await expect(table).toBeVisible();
  await expectAccessible(page);
  // At every width, both records of a relation are in sight, without a sideways scroll.
  const cut = await table.evaluate((element) => {
    const region = element.parentElement;
    return region ? region.scrollWidth > region.clientWidth : true;
  });
  expect(cut).toBe(false);
  await page.screenshot({ path: testInfo.outputPath("map.png"), fullPage: true });

  await page.getByLabel("Requirement status").selectOption("Contradictory");
  await expect(page.getByText(/^10 of 23 relations/)).toBeVisible();
  await table.getByRole("button", { name: "Citation “Jan 12, 2026”" }).first().press("Enter");
  const link = page.getByRole("link", { name: "Open the citation of service-date" });
  await expect(link).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("map-record.png") });

  await link.press("Enter");
  await expect(page.getByTestId("cited-place")).toBeVisible();
});
