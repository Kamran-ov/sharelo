// Ticket 093: amounts, lines, and what the device predicts. The two JSON files are run against the server too
// (backend/tests/test_shopping_changes.py, test_shopping_read.py).
import { readFileSync } from "node:fs";
import path from "node:path";

import { amountText, applyChanges, bySection, nameKey, readAmount, showAmount, toLines, type Change, type Section, type ShoppingItem, type TypedUnit, type Unit } from "./shopping";

const shared = <T,>(name: string) => JSON.parse(readFileSync(path.resolve(process.cwd(), `../backend/tests/fixtures/${name}`), "utf8")) as T;
const item = (over: Partial<ShoppingItem> = {}): ShoppingItem => ({ uid: "a", name: "Milk", amount_milli: null, unit: "", note: "", ticked: false, section: "other", ...over });
const shown = (items: ShoppingItem[]) => toLines(items).map((l) => [l.name, amountText(l), l.ticked]);

test.each(shared<[string, string][]>("093_name_keys.json"))("one product under every spelling: %j", (name, key) => {
  expect(nameKey(name)).toBe(key);
});

// ---- lines ----

const G = { unit: "g" as Unit };
test("500 g plus 1 kg is 1.5 kg", () => {
  const half = readAmount("500", "g")!;
  const one = readAmount("1", "kg")!;
  expect(shown([item({ name: "Flour", ...half }), item({ uid: "b", name: "flour", ...one })])).toEqual([["Flour", "1.5 kg", false]]);
});

test("2 pieces plus 1 kg stays two lines, and so does no amount", () => {
  const apples = (uid: string, over: object) => item({ uid, name: "Apples", ...over });
  expect(shown([apples("a", readAmount("2", "piece")!), apples("b", readAmount("1", "kg")!), apples("c", {})])).toEqual([
    ["Apples", "2 pcs", false],
    ["Apples", "1 kg", false],
    ["Apples", "", false],
  ]);
});

test("ml and l are one family, twice without an amount is one line", () => {
  expect(shown([item({ ...readAmount("250", "ml")! }), item({ uid: "b", ...readAmount("5", "dl")! })])).toEqual([["Milk", "750 ml", false]]);
  expect(shown([item(), item({ uid: "b" })])).toEqual([["Milk", "", false]]);
});

test("open and ticked are never one line; different notes are all shown once", () => {
  const rows = [item({ note: "oat" }), item({ uid: "b", note: "fresh" }), item({ uid: "c", note: "oat" }), item({ uid: "d" }), item({ uid: "e", ticked: true, note: "x" })];
  expect(toLines(rows).map((l) => [l.note, l.ticked, l.items.length])).toEqual([["oat · fresh", false, 4], ["x", true, 1]]);
});

test("sections come in the order of a shop, empty ones not at all", () => {
  const rows = [item({ name: "Soap", section: "care" }), item({ uid: "b", name: "Apples", section: "produce" })];
  expect(bySection(toLines(rows)).map((s) => s.label)).toEqual(["Fruit & vegetables", "Personal care"]);
});

// ---- amounts ----

test.each<[string, TypedUnit, number | null, string]>([
  ["1.5", "kg", 1_500_000, "1.5 kg"],
  ["1,5", "kg", 1_500_000, "1.5 kg"],
  ["0.333", "kg", 333_000, "333 g"],
  ["999", "g", 999_000, "999 g"],
  ["1000", "g", 1_000_000, "1 kg"],
  ["1250", "ml", 1_250_000, "1.25 l"],
  ["33", "cl", 330_000, "330 ml"],
  ["0.5", "piece", 500, "0.5 pcs"],
  ["1", "piece", 1_000, "1 pc"],
  ["1000", "piece", 1_000_000, "1000 pcs"],
  ["12.50", "g", 12_500, "12.5 g"],
  ["999.999999", "kg", 999_999_999, "999.999999 kg"],
  ["1000", "kg", null, ""],
  ["0", "g", null, ""],
  ["0.0001", "g", null, ""],
  ["1.2.3", "g", null, ""],
  ["-1", "g", null, ""],
  ["", "g", null, ""],
  ["two", "g", null, ""],
])("%s %s is %s", (text, unit, milli, back) => {
  const read = readAmount(text, unit);
  expect(read?.amount_milli ?? null).toBe(milli);
  if (!read) return;
  expect(amountText(read)).toBe(back);
  const again = showAmount(read)!;
  expect(readAmount(again.text, again.typed)).toEqual(read);
});

// ---- the prediction ----

interface Case {
  name: string;
  rows: Partial<ShoppingItem>[];
  changes: Change[];
  results: string[];
  after: Partial<ShoppingItem>[];
}
const CASES = shared<Case[]>("093_changes.json");

test.each(CASES)("the device predicts what the server does: $name", ({ rows, changes, after }) => {
  const start = rows.map((r) => item(r));
  const list = changes.map((change) => ({ change }));
  const once = applyChanges(start, list);
  expect(once).toEqual(after.map((r) => item(r)));
});

test.each(CASES)("an answer that has the change already gives the same list: $name", ({ rows, changes }) => {
  // The queue keeps a change until its answer is written down; a poll may bring its effect before that.
  const start = rows.map((r) => item(r));
  for (const change of changes) {
    const after = applyChanges(start, [{ change }]);
    expect(applyChanges(after, [{ change }])).toEqual(after);
  }
});

test("a tick takes only what was seen", () => {
  const litre = (uid: string, n: string) => item({ uid, ...readAmount(n, "l")! });
  const rows = applyChanges([litre("a", "2"), litre("b", "1")], [{ change: { type: "tick", items: ["a"] } }]);
  expect(shown(rows)).toEqual([["Milk", "2 l", true], ["Milk", "1 l", false]]);
});

test("undo of a removal shows the row again although the last list does not have it", () => {
  const milk = item();
  const undo = { change: { type: "restore", items: ["a"] } as Change, seen: [milk] };
  expect(applyChanges([], [undo])).toEqual([milk]);
  expect(applyChanges([milk], [undo])).toEqual([milk]);
});

test("a new row takes the section the group knows for it", () => {
  const known = (key: string): Section => (key === "tofu" ? "frozen" : "other");
  const add = (name: string, uid: string) => ({ change: { type: "add", item: uid, name } as Change });
  const rows = applyChanges([item({ section: "dairy" })], [add("TOFU", "b"), add("milk", "c"), add("Xyzzy", "d")], known);
  expect(rows.map((r) => r.section)).toEqual(["dairy", "frozen", "dairy", "other"]);
});

test("the rows that were given are not changed", () => {
  const rows = [Object.freeze(item())];
  applyChanges(rows, [{ change: { type: "tick", items: ["a"] } }]);
  expect(rows[0].ticked).toBe(false);
  expect(G.unit).toBe("g");
});
