// @vitest-environment node
import { getDocument } from "pdfjs-dist/legacy/build/pdf.mjs";
import { describe, expect, it } from "vitest";

import { createPdf, lineBox, type PdfLine } from "./pdf";

const line: PdfLine = { text: "Signed (copy) on Jan 5", x: 90, y: 200 };

describe("fixture PDF", () => {
  // The proposed box is on the page as shown. This checks it against PDF.js, not our own math.
  it.each([0, 90, 180, 270] as const)(
    "puts the text inside its box on a page rotated by %i",
    async (rotation) => {
      const task = getDocument({ data: createPdf([{ rotation, lines: [line] }]) });
      const page = await (await task.promise).getPage(1);
      const viewport = page.getViewport({ scale: 1.5 });
      expect([viewport.width, viewport.height]).toEqual([612 * 1.5, 792 * 1.5]);

      // PDF.js may return one line in pieces.
      const items = (await page.getTextContent()).items.filter(
        (item) => "str" in item && item.str.trim() !== "",
      ) as { str: string; width: number; transform: number[] }[];
      expect(items.map((item) => item.str.trim()).join(" ")).toBe(line.text);
      const ends = items.flatMap(({ transform, width }) => {
        const [a = 0, b = 0, , , e = 0, f = 0] = transform;
        const length = Math.hypot(a, b);
        return [0, width].map((distance) => {
          const [x, y] = viewport.convertToViewportPoint(
            e + (a / length) * distance,
            f + (b / length) * distance,
          ) as [number, number];
          return { x: x / viewport.width, y: y / viewport.height };
        });
      });
      const [left, top, right, bottom] = lineBox(line);
      expect(ends[0]?.x).toBeCloseTo(left, 4);
      expect(ends.at(-1)?.x).toBeCloseTo(right, 4);
      for (const { y } of ends) {
        expect(y).toBeGreaterThan(top);
        expect(y).toBeLessThan(bottom);
      }
      await task.destroy();
    },
  );
});
