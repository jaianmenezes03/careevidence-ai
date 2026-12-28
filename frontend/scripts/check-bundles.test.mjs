// @vitest-environment node
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { expect, it } from "vitest";

import { checkBundles } from "./check-bundles.mjs";

function build(content, name = "index.js") {
  const directory = mkdtempSync(join(tmpdir(), "bundle-"));
  mkdirSync(join(directory, "assets"));
  writeFileSync(join(directory, "assets", name), content);
  return directory;
}

const fixture = build("mockServiceWorker case_syn_fixture_01");

it("accepts a clean live build", () => {
  expect(checkBundles(build("app"), fixture)).toEqual([]);
});

it("rejects fixtures, the worker file and dev identity in the live build", () => {
  expect(checkBundles(build("case_syn_fixture_01"), fixture)).toHaveLength(1);
  expect(checkBundles(build("", "mockServiceWorker.js"), fixture)).toHaveLength(1);
  expect(checkBundles(build('"X-Dev-Roles"'), fixture)).toHaveLength(1);
});

it("fails when the fixture build lost its markers", () => {
  expect(checkBundles(build("app"), build("app"))).toHaveLength(2);
});
