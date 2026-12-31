import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import { walkFocus } from "./focusStops";
import { rewriteTexts } from "./rewriteTexts";
import { openScreen, screens, sidewaysScroll } from "./screens";

const COMPACT_WIDTH = 900;
const LONG_WORD = "Unbroken".repeat(20);
const pages = {
  ...screens,
  "S01 without a case": "/cases",
  "S06 list of failures": "/ai-lab/evaluations?evaluation=eval_syn_fixture_partial&view=failures",
  "S06 comparison":
    "/ai-lab/evaluations?evaluation=eval_syn_fixture_late_context&baseline=eval_syn_fixture_clean",
};

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations).toEqual([]);
}

/** 200% zoom leaves half of the pixels. A phone gets the narrowest page that WCAG 1.4.10 asks for. */
async function zoomIn(page: Page) {
  const { width, height } = page.viewportSize() ?? { width: 1280, height: 800 };
  await page.setViewportSize({
    width: width < COMPACT_WIDTH ? 320 : width / 2,
    height: height / 2,
  });
}

for (const [name, address] of Object.entries(pages)) {
  test(`${name}, zoomed in, keeps its width and shows every focus`, async ({ page }, testInfo) => {
    await zoomIn(page);
    await openScreen(page, address);
    expect(await sidewaysScroll(page)).toBe(0);
    await expectAccessible(page);
    await page.screenshot({ path: testInfo.outputPath("zoomed.png"), fullPage: true });
    const stops = await walkFocus(page);
    expect(stops.length).toBeGreaterThan(2);
    expect(stops.filter(({ problems }) => problems.length > 0)).toEqual([]);
  });

  test(`${name} takes very long words without a sideways scroll`, async ({ page }) => {
    await rewriteTexts(page, LONG_WORD);
    await zoomIn(page);
    await openScreen(page, address);
    expect(await sidewaysScroll(page)).toBe(0);
  });
}

test("the long words of the tests above are really on the page", async ({ page }) => {
  await rewriteTexts(page, LONG_WORD);
  await openScreen(page, screens.S02);
  await expect(page.getByText(LONG_WORD).first()).toBeAttached();
});

for (const [name, address] of Object.entries(pages)) {
  test(`${name} breaks a long ID only after its separators`, async ({ page }) => {
    await openScreen(page, address);
    const { marked, broken } = await page.evaluate(() => {
      const ids = [...document.querySelectorAll("span:has(> wbr)")];
      const parts = ids.flatMap((id) => [...id.childNodes].filter((node) => node.nodeType === 3));
      const isBroken = (part: Node) => {
        const range = document.createRange();
        range.selectNodeContents(part);
        // A part on two lines has two boxes at different heights.
        return new Set([...range.getClientRects()].map(({ top }) => Math.round(top))).size > 1;
      };
      return {
        marked: ids.length,
        // A list of IDs, a title and "referral-form" can also break at a space or a hyphen.
        broken: parts
          .map((part) => (isBroken(part) ? part.textContent : ""))
          .filter((text) => /^\w+[./]?$/.test(text ?? "")),
      };
    });
    expect(marked).toBeGreaterThan(0);
    expect(broken).toEqual([]);
  });
}
