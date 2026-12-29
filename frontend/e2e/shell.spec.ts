import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import { navigation } from "../src/app/screens";

const COMPACT_WIDTH = 900;
const paths = [
  ...navigation.flatMap(({ landing, screens }) => [landing, ...screens.map(({ path }) => path)]),
  "/nothing-here",
].map((path) =>
  path
    // An unknown run answers 404, and the browser reports it as an error. runs.spec.ts has that case.
    .replace(":runId", "run_syn_fixture_review")
    .replace(/:\w+/, "record_syn_with_a_long_identifier_0123456789"),
);

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations).toEqual([]);
}

for (const path of new Set(paths)) {
  test(`${path} is accessible and fits the page width`, async ({ page }, testInfo) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText("Synthetic workspace")).toBeVisible();
    await expect(page.getByRole("note")).toContainText("Fixture data");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBe(0);
    await expectAccessible(page);
    await page.screenshot({ path: testInfo.outputPath("screen.png"), fullPage: true });
    expect(errors).toEqual([]);
  });
}

test("the keyboard reaches the content and every area", async ({ page }, testInfo) => {
  await page.goto("/cases");
  // The page finishes loading before the fixtures start and the screen appears.
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to content" });
  await expect(skip).toBeFocused();
  await expect(skip).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();

  if ((page.viewportSize()?.width ?? 0) < COMPACT_WIDTH) {
    const button = page.getByRole("button", { name: "Menu" });
    await button.press("Enter");
    await expect(page.getByRole("dialog", { name: "Menu" })).toBeVisible();
    await expectAccessible(page);
    await page.screenshot({ path: testInfo.outputPath("menu.png") });
    await page.keyboard.press("Escape");
    await expect(button).toBeFocused();
    await button.press("Enter");
  }
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Governance" })
    .press("Enter");
  await expect(page).toHaveURL("/governance/permissions");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("main")).toBeFocused();
});
