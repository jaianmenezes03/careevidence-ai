import { readFileSync } from "node:fs";

import { expect, type Page, test } from "@playwright/test";

import { rewriteTexts } from "./rewriteTexts";
import { openScreen, screens } from "./screens";

const HOSTILE =
  '<img src="x" onerror="window.attacked=1"><script>window.attacked=1</script>' +
  '<svg onload="window.attacked=1"></svg><a href="javascript:window.attacked=1">open</a>';
const DOCUMENTS = "../data/fixtures/h2/hostile";

/** What the browser refused or reported. Empty at the end means that the policy fits the page. */
async function watch(page: Page): Promise<string[]> {
  const problems: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") problems.push(message.text());
  });
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("dialog", (dialog) => {
    problems.push(`Dialog: ${dialog.message()}`);
    void dialog.dismiss();
  });
  await page.exposeFunction("reportRefusal", (text: string) => problems.push(text));
  // Some refusals are not written to the console.
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      const { reportRefusal } = window as unknown as { reportRefusal: (text: string) => void };
      reportRefusal(`Refused by the policy: ${event.effectiveDirective} ${event.blockedURI}`);
    });
  });
  return problems;
}

/** Neither run nor turned into elements. The policy alone would hide the second problem. */
async function expectOnlyText(page: Page) {
  expect(await page.evaluate(() => "attacked" in window)).toBe(false);
  await expect(
    page.locator("[onerror], [onload], [href^='javascript:'], img[src='x']"),
  ).toHaveCount(0);
}

async function openDocument(page: Page, fileName: string) {
  const data = readFileSync(`${DOCUMENTS}/${fileName}`).toString("base64");
  await page.addInitScript((encoded) => {
    const original = window.fetch.bind(window);
    window.fetch = async (...request) => {
      const response = await original(...request);
      if (!response.headers.get("Content-Type")?.includes("pdf")) return response;
      const bytes = Uint8Array.from(atob(encoded), (character) => character.charCodeAt(0));
      return new Response(bytes, { headers: { "Content-Type": "application/pdf" } });
    };
  }, data);
  await openScreen(page, screens.S02);
}

for (const [name, address] of Object.entries(screens)) {
  test(`${name} shows hostile text as text, within the policy`, async ({ page }) => {
    const problems = await watch(page);
    await rewriteTexts(page, HOSTILE);
    await openScreen(page, address);
    await expectOnlyText(page);
    expect(problems).toEqual([]);
  });
}

test("the hostile text of the tests above is really on the page", async ({ page }) => {
  await rewriteTexts(page, HOSTILE);
  await openScreen(page, screens.S02);
  await expect(page.getByText(HOSTILE).first()).toBeAttached();
});

test("the document, the graph and a dialog work within the policy", async ({ page }) => {
  const problems = await watch(page);
  await openScreen(page, screens.S02);
  await expect(page.locator("canvas")).toBeVisible();

  await openScreen(page, `${screens.S03}&view=graph`);
  await expect(page.locator(".react-flow__node").first()).toBeVisible();

  await openScreen(page, "/cases/case_syn_fixture_01/evidence?run=run_syn_fixture_review");
  await page.getByRole("button", { name: "Request correction" }).press("Enter");
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await expect(page.locator("body")).toHaveCSS("overflow", "hidden");
  expect(problems).toEqual([]);
});

for (const fileName of ["active_script.pdf", "launch_action.pdf"]) {
  test(`${fileName} is drawn, and does nothing else`, async ({ page }) => {
    const problems = await watch(page);
    await openDocument(page, fileName);
    await expect(page.locator("canvas")).toBeVisible();
    expect(problems).toEqual([]);
  });
}

test("a web page named as a document is refused", async ({ page }) => {
  await openDocument(page, "web_page.pdf");
  await expect(page.getByText("This document could not be shown.")).toBeVisible();
  await expectOnlyText(page);
});

test("the policy stops a script written into the page, and other servers", async ({ page }) => {
  const problems = await watch(page);
  await openScreen(page, "/cases");
  await page.evaluate(() => {
    const script = document.createElement("script");
    script.textContent = "window.attacked = 1";
    document.body.append(script);
    const image = document.createElement("img");
    image.src = "https://example.invalid/x.png";
    document.body.append(image);
  });
  await expect.poll(() => problems.join("\n")).toContain("script-src-elem inline");
  await expect.poll(() => problems.join("\n")).toContain("img-src https://example.invalid");
  expect(await page.evaluate(() => "attacked" in window)).toBe(false);
});
