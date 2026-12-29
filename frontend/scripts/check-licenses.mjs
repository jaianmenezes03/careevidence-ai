// Checks every package in package-lock.json against the ADR-026 license rules.
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const ALLOWED = new Set([
  "MIT",
  "MIT-0",
  "ISC",
  "0BSD",
  "BSD-2-Clause",
  "BSD-3-Clause",
  "Apache-2.0",
  "BlueOak-1.0.0",
  "CC0-1.0",
  "Python-2.0",
]);

// Reviewed one by one: accepted for that package only, and only as a development tool.
const REVIEWED_DEV_ONLY = new Map([
  ["@axe-core/playwright", "MPL-2.0"],
  ["axe-core", "MPL-2.0"],
  ["caniuse-lite", "CC-BY-4.0"],
  ["lightningcss", "MPL-2.0"],
]);

// Lucide is replaced by Phosphor, and affectUI code is not allowed.
const BANNED = /^(lucide(-.+)?|@?affectui(\/.+)?)$/;

export function isAllowed(expression, allowed = ALLOWED) {
  const text = expression.replace(/[()]/g, "").trim();
  if (text.includes(" AND ") && text.includes(" OR ")) return false;
  if (text.includes(" OR ")) return text.split(" OR ").some((id) => allowed.has(id.trim()));
  return text.split(" AND ").every((id) => allowed.has(id.trim()));
}

// Shipped to the browser, so the exact package and version are reviewed. The Inter font is
// OFL-1.1: it may be bundled if its license text goes along (public/licenses/inter-ofl.txt).
const REVIEWED_SHIPPED = new Map([["@fontsource-variable/inter@6.0.1", "OFL-1.1"]]);

function isReviewed(name, license, entry, reviewed) {
  // lightningcss ships one binary package per platform, under the same license.
  const base = name.startsWith("lightningcss-") ? "lightningcss" : name;
  if (REVIEWED_SHIPPED.get(`${name}@${entry.version}`) === license) return true;
  return entry.dev === true && reviewed.get(base) === license;
}

export function findProblems(lock, reviewed = REVIEWED_DEV_ONLY) {
  const problems = [];
  for (const [path, entry] of Object.entries(lock.packages)) {
    if (path === "") continue;
    const name = path.slice(path.lastIndexOf("node_modules/") + "node_modules/".length);
    const license = typeof entry.license === "string" ? entry.license : "missing";
    if (BANNED.test(name)) problems.push(`${name}: banned by ADR-026`);
    else if (!isAllowed(license) && !isReviewed(name, license, entry, reviewed)) {
      problems.push(`${name}@${entry.version}: ${license}`);
    }
  }
  return problems;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const lock = JSON.parse(readFileSync(new URL("../package-lock.json", import.meta.url), "utf8"));
  const problems = findProblems(lock);
  for (const problem of problems) console.error(`license check: ${problem}`);
  console.log(
    `license check: ${Object.keys(lock.packages).length - 1} packages, ${problems.length} problem(s)`,
  );
  process.exitCode = problems.length ? 1 : 0;
}
