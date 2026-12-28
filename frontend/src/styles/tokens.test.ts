// @vitest-environment node
import { readFileSync } from "node:fs";

import { expect, it } from "vitest";

const css = readFileSync("src/styles/tokens.css", "utf8");

function luminance(token: string): number {
  const hex = new RegExp(`--color-${token}: #([0-9a-f]{6});`).exec(css)?.[1];
  if (!hex) throw new Error(`Unknown color token: ${token}`);
  const channel = (start: number) => {
    const value = parseInt(hex.slice(start, start + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(0) + 0.7152 * channel(2) + 0.0722 * channel(4);
}

function contrast(first: string, second: string): number {
  const [low = 0, high = 0] = [luminance(first), luminance(second)].sort((a, b) => a - b);
  return (high + 0.05) / (low + 0.05);
}

const backgrounds = ["canvas", "surface", "surface-subtle", "sage"];
const onEveryBackground = (tokens: string[]) =>
  tokens.flatMap((token) => backgrounds.map((background) => [token, background] as const));

it.each([
  ...onEveryBackground(["ink", "text", "secondary", "forest", "success"]),
  ["surface", "forest"],
  ["surface", "ink"],
  ["warning", "warning-bg"],
  ["danger", "danger-bg"],
  ["danger", "surface"],
  ["info", "info-bg"],
] as const)("text %s on %s reaches 4.5:1", (text, background) => {
  expect(contrast(text, background)).toBeGreaterThanOrEqual(4.5);
});

it.each(onEveryBackground(["focus", "control"]))(
  "%s edge on %s reaches 3:1",
  (edge, background) => {
    expect(contrast(edge, background)).toBeGreaterThanOrEqual(3);
  },
);
