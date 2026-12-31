// The live build must not contain fixtures, MSW or dev identity headers (ADR-026).
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

import { checkSize, FIRST_LOAD_LIMIT, measureFirstLoad } from "./bundle-size.mjs";

const FIXTURE_MARKERS = ["mockServiceWorker", "case_syn_fixture"];
const IDENTITY_MARKERS = ["x-dev-actor-id", "x-dev-tenant-id", "x-dev-roles", "x-dev-patients"];

export function findMarkers(directory, markers) {
  const files = readdirSync(directory, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name));
  const text = files.map((file) => `${file}\n${readFileSync(file, "latin1")}`.toLowerCase());
  return markers.filter((marker) => text.some((part) => part.includes(marker.toLowerCase())));
}

export function checkBundles(live, fixture) {
  const leaked = findMarkers(live, [...FIXTURE_MARKERS, ...IDENTITY_MARKERS]);
  const present = findMarkers(fixture, FIXTURE_MARKERS);
  return [
    ...leaked.map((marker) => `live build contains "${marker}"`),
    // Without this, a renamed marker would make the check above pass for nothing.
    ...FIXTURE_MARKERS.filter((marker) => !present.includes(marker)).map(
      (marker) => `fixture build does not contain "${marker}"`,
    ),
  ];
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const problems = [...checkBundles("dist", "dist-fixture"), ...checkSize("dist")];
  for (const problem of problems) console.error(`bundle check: ${problem}`);
  console.log(
    `bundle check: ${problems.length} problem(s), first load ${measureFirstLoad("dist")} of ${FIRST_LOAD_LIMIT} bytes in gzip`,
  );
  process.exitCode = problems.length ? 1 : 0;
}
