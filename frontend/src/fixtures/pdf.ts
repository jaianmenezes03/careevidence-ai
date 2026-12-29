// Writes the small synthetic PDFs of the fixture build. Nothing is copied from the corpus.
const WIDTH = 612;
const HEIGHT = 792;
const FONT_SIZE = 12;
// Every Courier character has the same width, so the box of a text is exact.
const CHARACTER_WIDTH = 0.6 * FONT_SIZE;

export interface PdfLine {
  text: string;
  /** Points from the left, and from the top to the baseline, on the page as shown. */
  x: number;
  y: number;
}

export interface PdfPage {
  rotation: 0 | 90 | 180 | 270;
  lines: PdfLine[];
}

/** Draws upright text on a page that the reader then rotates clockwise. */
const uprightMatrix: Record<PdfPage["rotation"], string> = {
  0: "1 0 0 1 0 0",
  90: `0 1 -1 0 ${String(HEIGHT)} 0`,
  180: `-1 0 0 -1 ${String(WIDTH)} ${String(HEIGHT)}`,
  270: `0 -1 1 0 0 ${String(WIDTH)}`,
};

/** Left, top, right and bottom of a line, 0 to 1, on the page as shown. */
export function lineBox({ text, x, y }: PdfLine): [number, number, number, number] {
  return [
    x / WIDTH,
    (y - 0.8 * FONT_SIZE) / HEIGHT,
    (x + text.length * CHARACTER_WIDTH) / WIDTH,
    (y + 0.3 * FONT_SIZE) / HEIGHT,
  ];
}

export function createPdf(pages: PdfPage[]): ArrayBuffer {
  const pageId = (index: number) => 4 + index * 2;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    `<< /Type /Pages /Count ${String(pages.length)} /Kids [${pages.map((_, index) => `${String(pageId(index))} 0 R`).join(" ")}] >>`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
  ];
  pages.forEach(({ rotation, lines }, index) => {
    const sideways = rotation === 90 || rotation === 270;
    const size = sideways ? [HEIGHT, WIDTH] : [WIDTH, HEIGHT];
    const text = lines.map(
      (line) =>
        `BT /F1 ${String(FONT_SIZE)} Tf ${String(line.x)} ${String(HEIGHT - line.y)} Td (${line.text.replace(/[\\()]/g, "\\$&")}) Tj ET`,
    );
    const content = [`${uprightMatrix[rotation]} cm`, ...text].join("\n");
    objects.push(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${size.join(" ")}] /Rotate ${String(rotation)} /Resources << /Font << /F1 3 0 R >> >> /Contents ${String(pageId(index) + 1)} 0 R >>`,
      `<< /Length ${String(content.length)} >>\nstream\n${content}\nendstream`,
    );
  });

  // Only ASCII is written, so the length of the text is its size in bytes.
  let file = "%PDF-1.4\n";
  const offsets = objects.map((body, index) => {
    const offset = file.length;
    file += `${String(index + 1)} 0 obj\n${body}\nendobj\n`;
    return offset;
  });
  const table = file.length;
  const size = String(objects.length + 1);
  file += `xref\n0 ${size}\n0000000000 65535 f \n`;
  file += offsets.map((offset) => `${String(offset).padStart(10, "0")} 00000 n \n`).join("");
  file += `trailer\n<< /Size ${size} /Root 1 0 R >>\nstartxref\n${String(table)}\n%%EOF\n`;
  return new TextEncoder().encode(file).buffer;
}
