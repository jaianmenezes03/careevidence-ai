import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const address = "/cases/case_syn_fixture_01/evidence?run=run_syn_fixture_review";

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations).toEqual([]);
}

test("a requirement shows its citations with the keyboard", async ({ page }, testInfo) => {
  await page.goto(address);
  const requirement = page.getByRole("button", { name: /^service-date/ });
  await expect(requirement).toBeVisible();
  await expectAccessible(page);

  await requirement.press("Enter");
  await expect(requirement).toHaveAttribute("aria-expanded", "true");
  await expect(requirement).toBeFocused();
  await expect(page.getByText("Page 1, row 4, column 2")).toBeVisible();
  await expect(page.getByText("“2026-01-21”")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("evidence.png"), fullPage: true });

  await page.reload();
  await expect(page.getByText("“2026-01-21”")).toBeVisible();
});
