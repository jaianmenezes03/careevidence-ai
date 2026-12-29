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

test("a run starts only after the confirmation, with the keyboard", async ({ page }, testInfo) => {
  await page.goto(`/cases?case=${caseId}`);
  const start = details(page).getByRole("button", { name: "Start run" });
  await start.press("Enter");
  const dialog = page.getByRole("alertdialog", { name: "Start a run?" });
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await expect(dialog.getByText("baseline-hybrid-v1")).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("start-run.png") });

  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(start).toBeFocused();

  await start.press("Enter");
  await dialog.getByRole("button", { name: "Start run" }).press("Enter");
  await expect(page).toHaveURL("/ai-lab/runs/run_syn_fixture_1");
  await expect(page.getByRole("main")).toBeFocused();
  await expect(page.getByRole("status")).toHaveText("Queued");

  await page.goBack();
  const run = details(page).getByRole("region", { name: "Run accepted" });
  await expect(run.getByText("QUEUED")).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("run-accepted.png") });
});

test("queues and filters narrow the list with the keyboard", async ({ page }, testInfo) => {
  await page.goto("/cases");
  const queues = page.getByRole("navigation", { name: "Queues" });
  await expect(queues.getByRole("link", { name: "All cases 8" })).toBeVisible();
  const queue = queues.getByRole("link", { name: /^Awaiting review/ });
  await queue.press("Enter");
  await expect(page).toHaveURL("/cases?queue=awaiting_review");
  await expect(page.getByText("2 cases shown")).toBeVisible();
  await expect(queue).toBeFocused();

  await page.getByLabel("Policy family").selectOption("fictional-policy-imaging");
  await expect(page.getByText("1 case shown")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
  await expectAccessible(page);
  await page.screenshot({ path: testInfo.outputPath("filtered.png"), fullPage: true });

  await page.reload();
  await expect(page.getByText("1 case shown")).toBeVisible();
  await queues.getByRole("link", { name: /^Closed/ }).press("Enter");
  await expect(page.getByText("1 case shown")).toBeVisible();
  await page.getByLabel("Policy family").selectOption("fictional-policy-device");
  await expect(page.getByText("No case matches these filters.")).toBeVisible();
  await expectAccessible(page);
});
