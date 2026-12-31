// @vitest-environment node
import { readFileSync } from "node:fs";

import { expect, it } from "vitest";

import { proposedOperations, waitingOperations } from "./operations";

const { paths } = JSON.parse(readFileSync("openapi/openapi.json", "utf8")) as {
  paths: Record<string, Record<string, unknown>>;
};
const gaps = readFileSync("../docs/frontend/api-gaps.md", "utf8");

it.each(proposedOperations)("$method $path is still a registered gap", ({ gap, method, path }) => {
  expect(paths[path]?.[method], "now real: use the generated client").toBeUndefined();
  const row = gaps.split("\n").find((line) => line.startsWith(`| ${gap} |`));
  expect(row).toContain(path);
});

it.each(waitingOperations)("$method $path is real and waits for its screen", (operation) => {
  const { gap, method, path } = operation;
  expect(paths[path]?.[method]).toBeDefined();
  const row = gaps.split("\n").find((line) => line.startsWith(`| ${gap} |`));
  expect(row).toContain(path);
});
