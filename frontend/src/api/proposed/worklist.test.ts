// @vitest-environment node
import { readFileSync } from "node:fs";

import { expect, it } from "vitest";

import { caseWorkShape } from "./worklist";

const { paths, components } = JSON.parse(readFileSync("openapi/openapi.json", "utf8")) as {
  paths: Record<string, { get: { parameters?: { in: string; name: string }[] } }>;
  components: { schemas: Record<string, { properties: Record<string, unknown> }> };
};

it("proposes only fields that the real case does not have", () => {
  const real = Object.keys(components.schemas.CaseDTO?.properties ?? {});
  expect(real).toContain("case_id");
  const nowReal = Object.keys(caseWorkShape).filter((field) => real.includes(field));
  expect(nowReal, "now real: use the generated client").toEqual([]);
});

it("proposes filters and totals that the real case list does not have", () => {
  const parameters = paths["/v1/cases"]?.get.parameters ?? [];
  expect(parameters.filter((parameter) => parameter.in === "query")).toEqual([]);
  expect(Object.keys(components.schemas.CaseListResponse?.properties ?? {}).sort()).toEqual([
    "count",
    "items",
  ]);
});
