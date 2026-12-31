// @vitest-environment node
import { readFileSync } from "node:fs";

import { expect, it } from "vitest";

import { caseWorkShape, totalsShape } from "./worklist";

const { paths, components } = JSON.parse(readFileSync("openapi/openapi.json", "utf8")) as {
  paths: Record<string, { get: { parameters?: { in: string; name: string }[] } }>;
  components: { schemas: Record<string, { properties: Record<string, unknown> }> };
};

const real = (schema: string) => Object.keys(components.schemas[schema]?.properties ?? {});

// The fields are real now, and this client still waits to move to the generated one.
it("uses only fields that the real case has", () => {
  expect(real("CaseDTO")).toEqual(expect.arrayContaining(Object.keys(caseWorkShape)));
});

it("uses only filters and totals that the real case list has", () => {
  const parameters = paths["/v1/cases"]?.get.parameters ?? [];
  const names = parameters.filter(({ in: place }) => place === "query").map(({ name }) => name);
  expect(names).toEqual(expect.arrayContaining(["queue", "policy_family"]));
  expect(real("CaseListResponse")).toEqual(
    expect.arrayContaining(["items", "totals", "policy_families"]),
  );
  expect(real("QueueTotalsDTO").sort()).toEqual(Object.keys(totalsShape).sort());
});
