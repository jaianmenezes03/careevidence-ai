import type { Page } from "@playwright/test";

const MOST_STOPS = 200;

interface Stop {
  name: string;
  problems: string[];
}

/** Goes through the page with Tab and says what is wrong with each place where the focus stops. */
export async function walkFocus(page: Page): Promise<Stop[]> {
  const stops: Stop[] = [];
  while (stops.length < MOST_STOPS) {
    await page.keyboard.press("Tab");
    const stop = await page.evaluate(() => {
      const element = document.activeElement;
      // The end of the page, or the first stop again inside a drawer.
      if (!(element instanceof HTMLElement || element instanceof SVGElement)) return null;
      if (element === document.body || element.dataset.focusSeen) return null;
      element.dataset.focusSeen = "true";
      const box = element.getBoundingClientRect();
      const [left, right] = [Math.max(box.left, 0), Math.min(box.right, innerWidth)];
      const [top, bottom] = [Math.max(box.top, 0), Math.min(box.bottom, innerHeight)];
      const problems: string[] = [];
      const style = getComputedStyle(element);
      if (style.outlineStyle === "none" || parseFloat(style.outlineWidth) === 0) {
        problems.push("no outline");
      }
      if (right <= left || bottom <= top) {
        problems.push("out of sight");
      } else {
        const over = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
        if (over && !element.contains(over) && !over.contains(element)) problems.push("covered");
      }
      const text = element.getAttribute("aria-label") ?? element.textContent;
      return { name: `${element.tagName} ${text.trim().slice(0, 60)}`, problems };
    });
    if (!stop) return stops;
    stops.push(stop);
  }
  throw new Error(`More than ${String(MOST_STOPS)} places where the focus stops`);
}
