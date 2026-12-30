import { readFile } from "node:fs/promises";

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

for (const [requirement, citation, pageNumber] of [
  ["service-date", "ev_syn_fixture_date_form", 1],
  // Stored sideways in the file, so this also checks the rotation.
  ["signed-referral", "ev_syn_fixture_signature", 2],
] as const) {
  test(`the mark covers the cited text on page ${String(pageNumber)}`, async ({
    page,
  }, testInfo) => {
    await page.goto(`${address}&requirement=${requirement}&citation=${citation}`);
    const mark = page.getByTestId("cited-place");
    await expect(mark).toBeVisible();
    await expectAccessible(page);
    await page.screenshot({ path: testInfo.outputPath("source.png") });
    for (const zoom of ["100%", "150%"]) {
      await expect(page.getByText(`zoom ${zoom}`)).toBeVisible();
      // The drawing at the new zoom replaces the canvas.
      await expect.poll(() => inkAround(page)).toEqual({ inside: true, below: false });
      await page.getByRole("button", { name: "Zoom in" }).press("Enter");
    }
  });
}

test("a citation opens by its ID, without a draft", async ({ page }, testInfo) => {
  await page.goto("/evidence/ev_syn_fixture_date_form");
  await expect(page.getByTestId("cited-place")).toBeVisible();
  await expect.poll(() => inkAround(page)).toEqual({ inside: true, below: false });
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
  // The hidden words of the page must not make the screen longer than its content.
  const below = await page.evaluate(() => {
    const main = document.querySelector("main")?.getBoundingClientRect().bottom ?? 0;
    const content = Math.max(window.innerHeight, Math.ceil(main + window.scrollY));
    return document.documentElement.scrollHeight - content;
  });
  expect(below).toBeLessThanOrEqual(1);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("citation.png"), fullPage: true });
});

test("two sources that disagree are shown side by side", async ({ page }, testInfo) => {
  await page.goto(`${address}&requirement=service-date`);
  await page.getByRole("button", { name: "Compare sources" }).press("Enter");
  const table = page.getByRole("table", { name: "Compared sources" });
  await expect(table.getByText("2026-01-21")).toBeVisible();
  await page.getByLabel("Second source").selectOption("3. Referral form, version v1");
  await expect(table.getByText("v2, replaces v1")).toBeVisible();
  await expectAccessible(page);
  // Side by side at every width, and nothing is cut.
  const [left, right] = await table.getByRole("columnheader").all();
  const [leftBox, rightBox] = [await left?.boundingBox(), await right?.boundingBox()];
  expect(leftBox?.y).toBe(rightBox?.y);
  const cut = await table.evaluate((element) =>
    [...element.querySelectorAll("td")].some((cell) => cell.scrollWidth > cell.clientWidth),
  );
  expect(cut).toBe(false);
  await page.screenshot({ path: testInfo.outputPath("comparison.png") });
  await page.getByRole("button", { name: /^Show in document: .* v1$/ }).press("Enter");
  await expect(page.getByTestId("cited-place")).toBeVisible();
});

test("a case goes from the inbox to its review and to the closed queue", async ({ page }) => {
  await page.goto("/cases?case=case_syn_fixture_04");
  await page.getByRole("link", { name: "Open evidence review" }).press("Enter");
  await page.getByRole("button", { name: "Mark draft as reviewed" }).press("Enter");
  await page.getByRole("button", { name: "Mark as reviewed" }).press("Enter");
  await expect(page.getByText("Finalized")).toBeVisible();
  // Inside the application, because a page load would start new fixtures. The open details hide the list.
  await page.goBack();
  await expect(page.getByRole("link", { name: "Closed 2", includeHidden: true })).toBeAttached();
  await expectAccessible(page);
});

test("a blocked draft says why, and takes a correction", async ({ page }, testInfo) => {
  await page.goto(address);
  const accept = page.getByRole("button", { name: "Mark draft as reviewed" });
  await expect(accept).toHaveAccessibleDescription(/dated-report: The document is missing/);
  await page.getByRole("button", { name: "Request correction" }).press("Enter");
  const dialog = page.getByRole("alertdialog");
  await dialog.getByLabel("Requirement").selectOption("dated-report");
  await dialog.getByLabel("What is wrong").selectOption("A source was not considered");
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("correction.png") });
  await dialog.getByRole("button", { name: "Request correction" }).press("Enter");
  await expect(page.getByText(/A new revision is being prepared/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Review", exact: true })).toBeFocused();
  await expectAccessible(page);
});

test("a reviewed draft can be exported", async ({ page }, testInfo) => {
  await page.goto("/cases/case_syn_fixture_01/evidence?run=run_syn_fixture_ready");
  await page.getByRole("button", { name: "Mark draft as reviewed" }).press("Enter");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Mark as reviewed" }).press("Enter");
  await expect(page.getByText("Finalized")).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("reviewed.png"), fullPage: true });
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export reviewed draft (JSON)" }).press("Enter"),
  ]);
  expect(download.suggestedFilename()).toBe("run_syn_fixture_ready-revision-1.json");
  const exported = JSON.parse(await readFile(await download.path(), "utf8")) as unknown;
  expect(exported).toMatchObject({ run_id: "run_syn_fixture_ready", draft_revision: 1 });
});

/** Looks for dark pixels under the mark, and in the empty line below it. */
function inkAround(page: Page) {
  return page.evaluate(() => {
    const mark = document.querySelector<HTMLElement>("[data-testid=cited-place]");
    const canvas = document.querySelector("canvas");
    const context = canvas?.getContext("2d");
    if (!mark || !canvas || !context) return undefined;
    const area = mark.getBoundingClientRect();
    const drawn = canvas.getBoundingClientRect();
    const scale = canvas.width / drawn.width;
    const hasInk = (top: number) => {
      const { data } = context.getImageData(
        (area.left - drawn.left) * scale,
        (top - drawn.top) * scale,
        area.width * scale,
        area.height * scale,
      );
      return data.some((value, index) => index % 4 === 0 && value < 128);
    };
    return { inside: hasInk(area.top), below: hasInk(area.bottom + area.height / 2) };
  });
}
