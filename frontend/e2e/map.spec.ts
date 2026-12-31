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
  // At first, a wide screen has the whole graph in sight. A phone starts with boxes big enough
  // to touch, so it shows a part.
  if ((page.viewportSize()?.width ?? 0) >= 1280) {
    for (const box of await boxes.all()) expect(await isInside(box, canvas)).toBe(true);
  }
  await page.screenshot({ path: testInfo.outputPath("graph.png"), fullPage: true });

  // In the middle of the graph, so also in sight on a phone.
  const middle = canvas.getByRole("button", { name: /^Requirement dated-report/ });
  await middle.click();
  await expect(page.getByText("No citation in this draft.")).toBeVisible();
  // Before the zoom: axe does not know that the frame cuts a box, and takes the hidden part as
  // something over the buttons above it.
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("graph-record.png") });
  if ((page.viewportSize()?.width ?? 0) < 1280) {
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }

  const zoomIn = page.getByRole("button", { name: "Zoom in" });
  for (let step = 0; step < 3; step += 1) await zoomIn.press("Enter");
  const last = boxes.last();
  await expect.poll(() => isInside(last, canvas)).toBe(false);
  // The keyboard brings a record that is out of sight into view.
  await boxes.nth(18).focus();
  await page.keyboard.press("Tab");
  await expect(last).toBeFocused();
  await expect.poll(() => isInside(last, canvas)).toBe(true);
  await page.keyboard.press("Enter");
  await expect(page.getByText(/it is not in this case/)).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("graph-zoom.png") });
});

/** Both are measured now, because the focus can also scroll the page. */
async function isInside(locator: Locator, canvas: Locator) {
  const [box, frame] = [await locator.boundingBox(), await canvas.boundingBox()];
  if (!box || !frame) return undefined;
  return (
    box.x >= frame.x &&
    box.y >= frame.y &&
    box.x + box.width <= frame.x + frame.width &&
    box.y + box.height <= frame.y + frame.height
  );
}
