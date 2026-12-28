// @vitest-environment node
import { readFileSync } from "node:fs";

import { expect, it } from "vitest";

import { normalize, typesFor } from "./api-schema.mjs";

const snapshot = readFileSync("openapi/openapi.json", "utf8");

it("ignores key order but not a changed contract", () => {
  const document = JSON.parse(snapshot);
  const reordered = Object.fromEntries(Object.entries(document).reverse());
  expect(normalize(reordered)).toBe(snapshot);
  delete document.components.schemas.CaseDTO.properties.policy_family;
  expect(normalize(document)).not.toBe(snapshot);
});

it("gives different types when a field changes", async () => {
  const document = JSON.parse(snapshot);
  document.components.schemas.CaseDTO.properties.case_id.type = "integer";
  expect(await typesFor(JSON.stringify(document))).not.toBe(await typesFor(snapshot));
});
