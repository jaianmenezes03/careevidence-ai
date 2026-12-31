import { expect, it } from "vitest";

import { findLimit, placeOf } from "./intervalScale";

const estimate = {
  kind: "estimate",
  clusters: 20,
  pairs: 20,
  gain: 0.1,
  low: -0.4,
  high: 0.2,
  p_value: 0.5,
  adjusted_p_value: 1,
  won: false,
} as const;

it("takes the farthest value on either side of zero", () => {
  expect(findLimit([{ ...estimate, low: 0 }, estimate])).toBe(0.4);
});

it("has no scale without an estimate", () => {
  expect(findLimit([{ kind: "not_comparable", obstacles: ["split"] }])).toBe(0);
});

it("keeps zero in the middle and both ends inside", () => {
  expect([-0.4, 0, 0.4].map((value) => placeOf(value, 0.4))).toEqual([2, 50, 98]);
  expect(placeOf(0, 0)).toBe(50);
});
