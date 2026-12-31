import type { Page } from "@playwright/test";

const RUN = "run=run_syn_fixture_review";

/** The eight screens of the design, each one with something to show. */
export const screens = {
  S01: "/cases?case=case_syn_fixture_01",
  S02: `/cases/case_syn_fixture_01/evidence?${RUN}&requirement=service-date&citation=ev_syn_fixture_date_form`,
  S03: `/knowledge/evidence/case_syn_fixture_01?${RUN}`,
  S04: "/ai-lab/runs/run_syn_fixture_review",
  S05: "/ai-lab/retrieval?challenger=r1-dense",
  S06: "/ai-lab/evaluations?evaluation=eval_syn_fixture_late_context",
  S07: `/ai-lab/routing?${RUN}`,
  S08: `/governance/permissions?${RUN}`,
};

/** Opens a screen and waits for its data, and not only for its title. */
export async function openScreen(page: Page, address: string) {
  await page.goto(address);
  // Hidden from the accessibility tree while a drawer is open.
  await page.locator("h1").waitFor({ state: "attached" });
  await page.waitForFunction(
    () => !/Loading |Opening the /.test(document.body.innerText),
    undefined,
    { polling: 100 },
  );
}

export const sidewaysScroll = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
