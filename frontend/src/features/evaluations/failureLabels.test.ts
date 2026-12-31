// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";

import { expect, it } from "vitest";

import { failureReason, reasonTexts } from "./failureLabels";

const folder = "../src/careevidence/evaluation/scorers";

it("explains only codes that a scorer uses", () => {
  const code = readdirSync(folder)
    .filter((name) => name.endsWith(".py"))
    .map((name) => readFileSync(`${folder}/${name}`, "utf8"))
    .join("\n");
  for (const reason of Object.keys(reasonTexts)) expect(code).toContain(`"${reason}"`);
});

it("does not invent a text for a new code", () => {
  expect(failureReason("brand_new")).toBe("Reason of the scorer");
});
