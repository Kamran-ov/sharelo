// Ticket 094: the prediction of both lists, the lines, and the dates.
import { readFileSync } from "node:fs";
import path from "node:path";

import { addDays, applyAll, half, howMuch, isNewIn094, isSoon, knowledge, stillThere, toPackLines, UNKNOWN, useBy, useByText, type AnyChange, type Arrival, type Pack, type PantryData, type Place, type Typical } from "./pantry";
import { applyChanges, nameKey, type Section, type ShoppingItem } from "./shopping";

const shared = <T,>(name: string): T => JSON.parse(readFileSync(path.resolve(__dirname, "../../../backend/tests/fixtures", name), "utf8")) as T;
const TODAY = "2026-12-30"; // the cases cross the end of a year
const TYPICAL: Typical[] = [
  { section: "dairy", fridge: 14, freezer: 90, cupboard: 14, opened: 4 },
  { section: "dry", fridge: 365, freezer: 365, cupboard: 365, opened: 60 },
];
const row = (over: Partial<ShoppingItem>): ShoppingItem => ({ uid: "a", name: "Milk", amount_milli: null, unit: "", note: "", ticked: false, section: "other", ...over });
const pack = (over: Partial<Pack> = {}): Pack => ({
  uid: "p",
  name: "Milk",
  amount_milli: null,
  unit: "",
  little: false,
  place: "fridge",
  best_before: null,
  since: TODAY,
  opened_on: null,
  touched_on: null,
  section: "dairy",
  ...over,
});
const data = (items: Pack[], products: PantryData["products"] = []): PantryData => ({ revision: 1, items, products, typical: TYPICAL });

// ---- the prediction ----

const DAYS = ["on", "since", "best_before", "opened_on", "touched_on"];
type Raw = Record<string, unknown>;
interface Case {
  name: string;
  rows?: Raw[];
  packs?: Raw[];
  products_before?: { name: string; food?: boolean; always_have?: boolean }[];
  changes: Raw[];
  results: string[];
  list?: Raw[];
  pantry: Raw[];
  products?: PantryData["products"];
}
/** Days are numbers from today in the file. */
const dated = (r: Raw): Raw =>
  Object.fromEntries(
    Object.entries(r).map(([k, v]) => [k, DAYS.includes(k) && typeof v === "number" ? addDays(TODAY, v) : k === "put" && Array.isArray(v) ? v.map((a) => dated(a as Raw)) : v]),
  );
const CASES = shared<Case[]>("094_changes.json");
/** The server's words for these products, as the suggestions would have brought them. */
const WORDS: Record<string, { section: Section; place: Place }> = {
  milk: { section: "dairy", place: "fridge" },
  "oat milk": { section: "dairy", place: "fridge" },
  eggs: { section: "dairy", place: "fridge" },
  cream: { section: "dairy", place: "fridge" },
  pasta: { section: "dry", place: "cupboard" },
};
const about = (key: string) => ({ ...UNKNOWN, ...WORDS[key] });
const sectionOf = (name: unknown) => about(nameKey(name as string)).section;
function before(c: Case) {
  const packs = (c.packs ?? []).map((p) => pack({ section: sectionOf(p.name), ...dated(p) }));
  const products = (c.products_before ?? []).map((p) => ({ food: null, always_have: false, ...p }));
  return { items: (c.rows ?? []).map((r) => row(r)), pantry: data(packs, products) };
}
const sent = (c: Case) => c.changes.map((change) => ({ change: dated(change) as unknown as AnyChange }));
const bare = (rows: ShoppingItem[]) => rows.map(({ section: _, ...r }) => r);

test.each(CASES)("the device predicts what the server does: $name", (c) => {
  const after = applyAll(before(c), sent(c), about);
  expect(bare(after.items)).toEqual(bare((c.list ?? []).map((r) => row(r))));
  expect(after.pantry!.items).toEqual(c.pantry.map((p) => pack({ section: sectionOf(p.name), ...dated(p) })));
  expect(after.pantry!.products).toEqual(c.products ?? []);
});

test.each(CASES)("an answer that has the change already gives the same: $name", (c) => {
  for (const one of sent(c)) {
    const after = applyAll(before(c), [one], about);
    // A list may be newer than the pantry: rows that are finished there bring nothing here.
    expect(applyAll(after, [one], about)).toEqual(after);
  }
});

test("the cases of the list are the same with and without a pantry", () => {
  for (const c of shared<{ rows: Raw[]; changes: Raw[] }[]>("093_changes.json")) {
    const items = c.rows.map((r) => row(r));
    const list = c.changes.map((change) => ({ change: change as unknown as AnyChange }));
    const alone = applyChanges(items, list as never);
    expect(applyAll({ items }, list).items).toEqual(alone);
    expect(applyAll({ items, pantry: data([]) }, list).items).toEqual(alone);
  }
});

test("a change of the pantry says nothing about the list while the pantry is not loaded", () => {
  const used: AnyChange = { type: "used_up", items: ["p"], item: "x", on: TODAY };
  expect(applyAll({ items: [row({})] }, [{ change: used }])).toEqual({ items: [row({})] });
});

test("undo shows a pack again although the last answer does not have it", () => {
  const milk = pack();
  const undo = { change: { type: "back", items: ["p"] } as AnyChange, packs: [milk] };
  for (const items of [[], [milk]]) expect(applyAll({ items: [], pantry: data(items) }, [undo]).pantry!.items).toEqual([milk]);
});

test("a pack that somebody has touched stays when its row is unticked", () => {
  const changes: AnyChange[] = [
    { type: "finish", items: ["a"], on: TODAY, put: [{ item: "p", items: ["a"], name: "Milk" }] },
    { type: "seen", items: ["p"], on: TODAY },
    { type: "untick", items: ["a"] },
  ];
  const both = { items: [row({ ticked: true })], pantry: data([]) };
  expect(applyAll(both, changes.map((change) => ({ change }))).pantry!.items.map((p) => p.uid)).toEqual(["p"]);
});

test("what was given is not changed", () => {
  const milk = Object.freeze(pack());
  applyAll({ items: [], pantry: data([milk]) }, [{ change: { type: "left", items: ["p"], on: TODAY, little: true } }]);
  expect(milk.little).toBe(false);
});

test("what is known about products: the last list wins, and a list of 093 says neither food nor place", () => {
  const known = knowledge([{ name: "Soap", section: "care", food: false, place: "cupboard" }, { name: "Milk", section: "other" }], [{ name: "MILK", section: "dairy", food: true, place: "fridge" }]);
  expect(known("soap")).toEqual({ section: "care", food: false, place: "cupboard" });
  expect(known("milk")).toEqual({ section: "dairy", food: true, place: "fridge" });
  expect(knowledge([{ name: "Milk", section: "dairy" }])("milk")).toEqual({ section: "dairy", food: true, place: "cupboard" });
  expect(known("xyzzy")).toEqual(UNKNOWN);
});

test("only what the app of 093 does not know is new", () => {
  const old: AnyChange["type"][] = ["add", "tick", "untick", "edit", "remove", "restore", "finish", "section"];
  const fresh: AnyChange["type"][] = ["put", "used_up", "relist", "back", "pantry_remove", "left", "opened", "seen", "pantry_edit", "product"];
  expect(old.map((type) => isNewIn094({ type } as AnyChange))).toEqual(old.map(() => false));
  expect(fresh.map((type) => isNewIn094({ type } as AnyChange))).toEqual(fresh.map(() => true));
});

// ---- lines ----

test("packs are not summed; only \"have it\" without a date is one line", () => {
  const half = { amount_milli: 500_000, unit: "g" } as const;
  const lines = toPackLines([
    pack({ uid: "1", name: "Pasta", place: "cupboard", ...half }),
    pack({ uid: "2", name: "pasta", place: "cupboard", ...half }),
    pack({ uid: "3", since: "2026-12-01" }),
    pack({ uid: "4", name: "milk", little: true }),
    pack({ uid: "5", place: "cupboard" }),
    pack({ uid: "6", best_before: "2027-01-02" }),
  ]);
  expect(lines.map((l) => l.packs.map((p) => p.uid))).toEqual([["3", "4"], ["5"], ["6"], ["1"], ["2"]]);
  // It shows the newest: bought again is "have it", whatever was left of the old one.
  expect(lines[0]).toMatchObject({ name: "milk", little: true, since: TODAY });
  expect(new Set(lines.map((l) => l.id)).size).toBe(5);
});

test.each([
  [1_000_000, "ml", 500_000],
  [333, "g", 167],
  [6_000, "piece", 3_000],
  [5_000, "piece", 3_000],
  [1_000, "piece", 500],
  [500, "piece", 250],
] as const)("half of %s %s is %s", (amount_milli, unit, left) => {
  expect(half({ amount_milli, unit })).toEqual({ amount_milli: left, unit });
});
test("without an amount there is nothing to halve", () => expect(half({ amount_milli: null, unit: "" })).toBeNull());

test("how much there is, in words", () => {
  expect([pack(), pack({ little: true }), pack({ amount_milli: 1_500_000, unit: "g" })].map(howMuch)).toEqual(["", "little left", "1.5 kg"]);
});

// ---- dates ----

test.each([
  ["a typed date", { best_before: "2027-01-05" }, "2027-01-05", false],
  ["a typed date far away, before the typical one is asked", { best_before: "2027-06-01" }, "2027-06-01", false],
  ["nothing typed", {}, "2027-01-13", true],
  ["the freezer", { place: "freezer" }, "2027-03-30", true],
  ["opened", { opened_on: "2026-12-30" }, "2027-01-03", true],
  ["opened long before the typed date", { best_before: "2027-02-01", opened_on: "2026-12-30" }, "2027-01-03", true],
  ["opened, and the typed date is earlier", { best_before: "2027-01-01", opened_on: "2026-12-30" }, "2027-01-01", false],
  ["opened, and the typed date is the same day", { best_before: "2027-01-03", opened_on: "2026-12-30" }, "2027-01-03", false],
  ["opened in the freezer", { place: "freezer", opened_on: "2026-12-30" }, "2027-03-30", true],
  ["a leap day", { since: "2028-02-15" }, "2028-02-29", true],
] as const)("the date of a pack: %s", (_, over, date, estimate) => {
  expect(useBy(pack(over), TYPICAL)).toEqual({ date, estimate });
});

test("without a typical time there is only the typed date", () => {
  expect(useBy(pack({ section: "other", opened_on: TODAY }), TYPICAL)).toBeNull();
  expect(useBy(pack({ section: "other", best_before: "2027-01-05" }), TYPICAL)).toEqual({ date: "2027-01-05", estimate: false });
});

test("use soon is today, the next three days, and the past", () => {
  const soon = (date: string) => isSoon({ date, estimate: false }, TODAY);
  expect(["2026-01-01", "2026-12-30", "2027-01-02", "2027-01-03"].map(soon)).toEqual([true, true, true, false]);
  expect(isSoon(null, TODAY)).toBe(false);
});

test("an estimate is always called an estimate, and a typed date never", () => {
  const sections: Section[] = ["dairy", "dry", "other"];
  const places: Place[] = ["fridge", "freezer", "cupboard"];
  let seen = 0;
  for (const section of sections)
    for (const place of places)
      for (const opened_on of [null, "2026-12-01", TODAY])
        for (const best_before of [null, "2026-12-15", "2027-01-20"])
          for (const since of ["2025-01-01", TODAY]) {
            const by = useBy(pack({ section, place, opened_on, best_before, since }), TYPICAL);
            if (!by) continue;
            const text = useByText(by, TODAY);
            const typed = by.date === best_before;
            expect(/^Estimate: /.test(text), text).toBe(!typed);
            expect(/Best before/.test(text), text).toBe(typed);
            seen++;
          }
  expect(seen).toBeGreaterThan(100);
});

test("the words for a date", () => {
  const text = (date: string, estimate: boolean) => useByText({ date, estimate }, TODAY);
  expect([text("2026-12-31", false), text("2026-12-29", false)]).toEqual(["Best before 31 Dec", "Best before was 29 Dec"]);
  expect([text("2026-12-31", true), text("2026-12-29", true)]).toEqual(["Estimate: about 31 Dec", "Estimate: was about 29 Dec"]);
  expect(text("2027-01-05", false)).toBe("Best before 5 Jan 2027"); // another year is said
  expect(useByText({ date: TODAY, estimate: false }, TODAY)).toBe("Best before 30 Dec"); // today is not past
});

// ---- "Still there?" ----

test("still there: nobody touched it for long, the longest first, at most five", () => {
  const old = (uid: string, since: string, over: Partial<Pack> = {}) => pack({ uid, name: uid, since, ...over });
  const lines = toPackLines([
    old("fridge 21 days", "2026-12-09"),
    old("fridge 20 days", "2026-12-10"),
    old("freezer 21 days", "2026-12-09", { place: "freezer" }),
    old("cupboard 90 days", "2026-10-01", { place: "cupboard" }),
    old("cupboard 89 days", "2026-10-02", { place: "cupboard" }),
    old("confirmed yesterday", "2026-01-01", { touched_on: "2026-12-29" }),
  ]);
  expect(stillThere(lines, TODAY).map((l) => l.name)).toEqual(["cupboard 90 days", "fridge 21 days"]);
  const many = toPackLines(Array.from({ length: 9 }, (_, i) => old(`${i}`, `2026-01-0${i + 1}`)));
  expect(stillThere(many, TODAY).map((l) => l.name)).toEqual(["0", "1", "2", "3", "4"]);
});

test("an arrival that names no place takes the usual one", () => {
  const put: Arrival[] = [{ item: "p", items: ["a"], name: "Milk" }];
  const after = applyAll({ items: [row({ ticked: true })], pantry: data([]) }, [{ change: { type: "finish", items: ["a"], on: TODAY, put } }], about);
  expect(after.pantry!.items[0].place).toBe("fridge");
});
