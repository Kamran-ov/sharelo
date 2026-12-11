// Ticket 058: a picker never offers an archived, hidden or other household's category. Every
// `<optgroup>` of the category tree is built from `pickerTree(` (or `filterTree(` in a filter,
// where archived ones are offered marked) within the few lines above it, and the two shared
// pickers (CategoryPicker, CategoryCombo) go through lib/categories.ts.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const SRC = path.resolve(__dirname, "..", "src");
const LOOKBACK = 3;

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

const SOURCE = /\b(pickerTree|filterTree)\(/;

/** `line: text` for every category `<optgroup>` not built from the picker helpers. */
export function unfilteredOptgroups(text: string): string[] {
  const lines = text.split("\n");
  return lines.flatMap((line, i) => {
    if (!/<optgroup\b/.test(line)) return [];
    const above = lines.slice(Math.max(0, i - LOOKBACK), i + 1).join("\n");
    // Only category trees: the parent/children shape (p.children / parent.children) follows.
    const below = lines.slice(i, i + 4).join("\n");
    if (!/\.children\.map\(/.test(below)) return [];
    return SOURCE.test(above) ? [] : [`${i + 1}: ${line.trim()}`];
  });
}

test("every category optgroup comes from pickerTree or filterTree", () => {
  const offenders = walk(SRC)
    .filter((f) => /\.tsx$/.test(f) && !/\.test\.tsx$/.test(f))
    .flatMap((f) => unfilteredOptgroups(readFileSync(f, "utf8")).map((l) => `${path.relative(SRC, f)}:${l}`));
  expect(offenders).toEqual([]);
});

test("the shared pickers go through the category helper", () => {
  const picker = readFileSync(path.join(SRC, "components/CategoryPicker.tsx"), "utf8");
  const combo = readFileSync(path.join(SRC, "desktop/ui/CategoryCombo.tsx"), "utf8");
  expect(picker).toMatch(/pickerTree\(fullTree, current\)/);
  expect(combo).toMatch(/leafOptions\(tree, value\)/);
});

test("the scan catches a planted unfiltered optgroup", () => {
  const planted = ["{tree.map((p) => (", "  <optgroup key={p.id} label={p.name}>", "    {p.children.map((k) => (", "      <option key={k.id}>{k.name}</option>"].join("\n");
  expect(unfilteredOptgroups(planted)).toHaveLength(1);
  expect(unfilteredOptgroups(planted.replace("tree.map", "pickerTree(tree).map"))).toEqual([]);
});
