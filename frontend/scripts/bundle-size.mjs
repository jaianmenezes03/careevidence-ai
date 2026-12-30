// What a person downloads before the first screen (docs/plans/FE-F7-plan.md, F7.1).
import { readdirSync, readFileSync } from "node:fs";
import { basename, join } from "node:path";
import { gzipSync } from "node:zlib";

/** JavaScript of the first load, in gzip bytes. Approved on 2026-12-30, when this check measured 219 kB. */
export const FIRST_LOAD_LIMIT = 260_000;

/** Heavy screens that load only when they are opened. */
const ON_DEMAND = ["DocumentViewer", "MapGraph"];

const FIRST_FILE = /<(?:script|link)\b[^>]*?(?:src|href)="[^"]*?([^"/]+\.js)"/g;
// "import(" is left out on purpose, because it loads later.
const STATIC_IMPORT = /(?:\bfrom|\bimport)\s*["']\.\/([^"']+\.js)["']/g;

const matches = (text, pattern) => [...text.matchAll(pattern)].map(([, name]) => basename(name));

/** The files that the page loads at once, with everything that they import at once. */
export function firstLoadFiles(directory) {
  const pending = matches(readFileSync(join(directory, "index.html"), "utf8"), FIRST_FILE);
  const files = new Set();
  for (let name = pending.pop(); name !== undefined; name = pending.pop()) {
    if (files.has(name)) continue;
    files.add(name);
    pending.push(...matches(readFileSync(join(directory, "assets", name), "utf8"), STATIC_IMPORT));
  }
  return [...files];
}

export function measureFirstLoad(directory) {
  return firstLoadFiles(directory)
    .map((name) => gzipSync(readFileSync(join(directory, "assets", name))).length)
    .reduce((total, size) => total + size, 0);
}

export function checkSize(directory, limit = FIRST_LOAD_LIMIT) {
  const files = firstLoadFiles(directory);
  // Without this, a new layout of the build would make the check pass for nothing.
  if (files.length === 0) return ["index.html loads no JavaScript that this check can find"];
  const size = measureFirstLoad(directory);
  const assets = readdirSync(join(directory, "assets"));
  const isPart = (part) => (name) => name.startsWith(`${part}-`) && name.endsWith(".js");
  return [
    ...(size > limit
      ? [`the first load has ${String(size)} bytes in gzip, over the limit of ${String(limit)}`]
      : []),
    ...ON_DEMAND.filter((part) => !assets.some(isPart(part)) || files.some(isPart(part))).map(
      (part) => `${part} is in the first load, or has another name`,
    ),
  ];
}
