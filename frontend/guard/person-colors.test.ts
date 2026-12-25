// Ticket 063: the person colours are readable for everyone. Checked on the tokens themselves, in
// both themes: 3:1 against the card, and far enough apart for normal and colour-blind vision
// (protanopia, deuteranopia; Machado et al. 2009, severity 1; distance in OKLab ×100).
// Slots 1-3 (a household and one more) are apart in every combination; beyond that neighbours
// are. No eight hues are apart in all 28 pairs, which is why a name is always shown too.
import { readFileSync } from "node:fs";
import path from "node:path";

import { contrast, parseTokens } from "../src/lib/designTokens";

const read = (rel: string) => readFileSync(path.resolve(__dirname, "..", rel), "utf8");
const themes = parseTokens(read("src/styles/tokens.css"));
const SLOTS = [1, 2, 3, 4, 5, 6, 7, 8];
const CVD_MIN = 8;
const NORMAL_MIN = 15;

type V3 = [number, number, number];
const VISION: Record<string, V3[]> = {
  normal: [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
  protanopia: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  deuteranopia: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
};

function linear(hex: string): V3 {
  return [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as V3;
}

const times = (m: V3[], v: V3) => m.map((row) => Math.min(1, Math.max(0, row[0] * v[0] + row[1] * v[1] + row[2] * v[2]))) as V3;

function oklab([r, g, b]: V3): V3 {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}

function distance(a: string, b: string, vision: string): number {
  const [x, y] = [a, b].map((c) => oklab(times(VISION[vision], linear(c))));
  return 100 * Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]);
}

function tooClose(colours: string[]): string[] {
  const pairs = colours.flatMap((_, i) => colours.slice(i + 1).map((_, k) => [i, i + 1 + k])).filter(([i, j]) => j === i + 1 || j < 3);
  return pairs.flatMap(([i, j]) =>
    Object.keys(VISION)
      .filter((v) => distance(colours[i], colours[j], v) < (v === "normal" ? NORMAL_MIN : CVD_MIN))
      .map((v) => `${i + 1}-${j + 1} ${v}`),
  );
}

describe.each(["light", "dark"] as const)("person colours, %s", (theme) => {
  const tokens = themes[theme];
  const colours = SLOTS.map((n) => tokens[`--person-${n}`]);

  test("test_every_slot_has_contrast_against_the_card", () => {
    for (const c of colours) expect(contrast(c, tokens["--surface-card"])).toBeGreaterThanOrEqual(3);
  });

  test("test_slots_are_apart_for_normal_and_colour_blind_vision", () => {
    expect(tooClose(colours)).toEqual([]);
  });
});

test("test_dark_theme_has_its_own_steps", () => {
  for (const n of SLOTS) expect(themes.dark[`--person-${n}`]).not.toBe(themes.light[`--person-${n}`]);
});

test("test_the_check_catches_two_colours_that_look_alike", () => {
  const same = themes.light["--person-1"];
  expect(tooClose([same, same, themes.light["--person-3"]])).not.toEqual([]);
});

test("test_every_slot_has_a_theme_class", () => {
  const theme = read("src/styles/theme.css");
  for (const n of SLOTS) expect(theme).toContain(`--color-person-${n}: var(--person-${n});`);
});
