import AxeBuilder from "@axe-core/playwright";
import { expect, type Locator, type Page, test } from "@playwright/test";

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
  // A wide screen starts with the graph, and a phone with the table.
  const wide = (page.viewportSize()?.width ?? 0) >= 900;
  await expect(page.getByRole("tab", { name: wide ? "Graph" : "Table" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.getByRole("tab", { name: "Table" }).click();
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

test("the graph shows the same records, with zoom and keyboard", async ({ page }, testInfo) => {
  const loaded: string[] = [];
  page.on("request", (request) => loaded.push(request.url()));
  await page.goto("/cases");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(loaded.filter((url) => url.includes("MapGraph"))).toEqual([]);

  await page.goto("/knowledge/evidence/case_syn_fixture_01?run=run_syn_fixture_review&view=graph");
  const canvas = page.getByRole("application", { name: "Evidence graph" });
  const boxes = canvas.getByRole("button");
  await expect(boxes).toHaveCount(20);
  await expect(canvas.locator(".react-flow__edge")).toHaveCount(23);
  await expectAccessible(page);
  const frame = await canvas.boundingBox();
  // At first, the whole graph is in sight.
  for (const box of await boxes.all()) expect(await isInside(box, frame)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("graph.png"), fullPage: true });

  await boxes.first().click();
  await expect(boxes.first()).toHaveAttribute("aria-pressed", "true");
  if ((page.viewportSize()?.width ?? 0) < 1280) await page.keyboard.press("Escape");

  const zoomIn = page.getByRole("button", { name: "Zoom in" });
  for (let step = 0; step < 6; step += 1) await zoomIn.press("Enter");
  const last = boxes.last();
  await expect.poll(() => isInside(last, frame)).toBe(false);
  // The keyboard brings a record that is out of sight into view.
  await boxes.nth(18).focus();
  await page.keyboard.press("Tab");
  await expect(last).toBeFocused();
  await expect.poll(() => isInside(last, frame)).toBe(true);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Its relations" })).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("graph-record.png") });
});

type Box = { x: number; y: number; width: number; height: number } | null;

async function isInside(locator: Locator, frame: Box) {
  const box = await locator.boundingBox();
  if (!box || !frame) return undefined;
  return (
    box.x >= frame.x &&
    box.y >= frame.y &&
    box.x + box.width <= frame.x + frame.width &&
    box.y + box.height <= frame.y + frame.height
  );
}
