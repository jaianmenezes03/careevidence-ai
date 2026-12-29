import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const DESKTOP_WIDTH = 1280;
const caseId = "case_syn_fixture_02";

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations).toEqual([]);
}

const isDesktop = (page: Page) => (page.viewportSize()?.width ?? 0) >= DESKTOP_WIDTH;
const details = (page: Page) =>
  page.getByRole(isDesktop(page) ? "region" : "dialog", { name: "Case details" });

test("a case opens from the list with the keyboard", async ({ page }, testInfo) => {
  await page.goto("/cases");
  const link = page.getByRole("link", { name: caseId });
  await expect(link).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("list.png"), fullPage: true });

  await link.press("Enter");
  await expect(page).toHaveURL(`/cases?case=${caseId}`);
  await expect(details(page).getByText("patient_syn_fixture_02")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("details.png") });

  if (!isDesktop(page)) {
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page).toHaveURL("/cases");
  }
  await expect(link).toBeFocused();
});

test("a link opens a case, and explains one that is not accessible", async ({ page }) => {
  await page.goto(`/cases?case=${caseId}`);
  await expect(details(page).getByText("patient_syn_fixture_02")).toBeVisible();
  await page.goto("/cases?case=unknown");
  await expect(details(page).getByRole("alert")).toContainText("you do not have access");
  await expectAccessible(page);
});
