// @vitest-environment node
import { randomBytes } from "node:crypto";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { expect, it } from "vitest";

import { checkSize, firstLoadFiles, measureFirstLoad } from "./bundle-size.mjs";

const lazy = {
  "MapGraph-a1.js": 'import{a}from"./index-a1.js"',
  "DocumentViewer-a1.js": 'import{a}from"./index-a1.js"',
};

function build(files, html = '<script type="module" crossorigin src="/assets/index-a1.js">') {
  const directory = mkdtempSync(join(tmpdir(), "size-"));
  mkdirSync(join(directory, "assets"));
  writeFileSync(join(directory, "index.html"), html);
  for (const [name, content] of Object.entries(files)) {
    writeFileSync(join(directory, "assets", name), content);
  }
  return directory;
}

const app = 'const a=()=>import("./MapGraph-a1.js");const b=()=>import(`./DocumentViewer-a1.js`)';

it("counts the first file and what it imports at once, not what loads later", () => {
  const directory = build({
    ...lazy,
    "index-a1.js": `import{r}from"./react-a1.js";import"./side-a1.js";${app}`,
    "react-a1.js": 'import{i}from"./index-a1.js"',
    "side-a1.js": "",
    "preloaded-a1.js": "",
  });
  expect(firstLoadFiles(directory).sort()).toEqual(["index-a1.js", "react-a1.js", "side-a1.js"]);
  const html =
    '<script src="/assets/index-a1.js"></script><link rel="modulepreload" href="/assets/side-a1.js">';
  expect(firstLoadFiles(build({ "index-a1.js": "", "side-a1.js": "" }, html))).toHaveLength(2);
});

it("accepts the exact limit and refuses one byte more", () => {
  // Random, so it does not get smaller in gzip.
  const directory = build({ ...lazy, "index-a1.js": app + randomBytes(2_000).toString("hex") });
  const size = measureFirstLoad(directory);
  expect(checkSize(directory, size)).toEqual([]);
  expect(checkSize(directory, size - 1)).toEqual([expect.stringContaining("over the limit")]);
});

it("refuses a heavy screen in the first load", () => {
  const imported = build({ ...lazy, "index-a1.js": `import"./MapGraph-a1.js";${app}` });
  expect(checkSize(imported)).toEqual([expect.stringContaining("MapGraph")]);
  const { "MapGraph-a1.js": viewer } = lazy;
  const merged = build({ "DocumentViewer-a1.js": viewer, "index-a1.js": app });
  expect(checkSize(merged)).toEqual([expect.stringContaining("MapGraph")]);
});

it("fails when it finds nothing to measure", () => {
  expect(checkSize(build(lazy, "<p>Nothing</p>"))).toHaveLength(1);
});
