// @vitest-environment node
import { describe, expect, it } from "vitest";

import { findProblems, isAllowed } from "./check-licenses.mjs";

const lock = (name, license, dev = false) => ({
  packages: { "": {}, [`node_modules/${name}`]: { version: "1.0.0", license, dev } },
});

describe("license check", () => {
  it.each(["MIT", "(MIT OR GPL-3.0-only)", "MIT AND ISC"])("accepts %s", (license) => {
    expect(isAllowed(license)).toBe(true);
  });

  it.each(["GPL-3.0-only", "MIT AND GPL-3.0-only", "MIT OR ISC AND GPL-3.0-only", "UNLICENSED"])(
    "rejects %s",
    (license) => {
      expect(isAllowed(license)).toBe(false);
    },
  );

  it("rejects a package without a declared license", () => {
    expect(findProblems(lock("mystery", undefined))).toEqual(["mystery@1.0.0: missing"]);
  });

  it("rejects banned packages even when the license is fine", () => {
    expect(findProblems(lock("lucide-react", "ISC"))).toHaveLength(1);
    expect(findProblems(lock("@affectui/react", "MIT"))).toHaveLength(1);
  });

  it("accepts the shipped Inter font only in the reviewed version and license", () => {
    const inter = (version, license) => ({
      packages: { "node_modules/@fontsource-variable/inter": { version, license } },
    });
    expect(findProblems(inter("6.0.1", "OFL-1.1"))).toEqual([]);
    expect(findProblems(inter("6.0.2", "OFL-1.1"))).toHaveLength(1);
    expect(findProblems(inter("6.0.1", "UNLICENSED"))).toHaveLength(1);
    expect(findProblems(lock("other-font", "OFL-1.1"))).toHaveLength(1);
  });

  it("accepts a reviewed license for that package only, and only in development", () => {
    const reviewed = new Map([["some-data", "CC-BY-4.0"]]);
    expect(findProblems(lock("some-data", "CC-BY-4.0", true), reviewed)).toEqual([]);
    expect(findProblems(lock("some-data", "CC-BY-4.0", false), reviewed)).toHaveLength(1);
    expect(findProblems(lock("other-data", "CC-BY-4.0", true), reviewed)).toHaveLength(1);
  });
});
