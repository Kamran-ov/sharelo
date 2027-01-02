import { toPackLines, type Pack } from "./pantry";
import { confirmBody, notOnReceipt, sortLines, type Known, type ReviewLine } from "./receiptReading";
import { toLines, type ShoppingItem } from "./shopping";

const TODAY = "2027-03-02";

const line = (name: string, over: Partial<ReviewLine> = {}): ReviewLine => ({ item: `i-${name}`, line: 0, printed: name.toUpperCase(), sure: true, name, readAs: name, food: true, ...over });
const ticked = (...names: string[]) => toLines(names.map((name, n): ShoppingItem => ({ uid: `t${n}`, name, amount_milli: null, unit: "", note: "", ticked: true, section: "other" })));
const pack = (name: string, since: string, over: Partial<Pack> = {}): Pack => ({ uid: `p-${name}-${since}`, name, amount_milli: 1000, unit: "piece", little: false, place: "fridge", best_before: null, since, opened_on: null, touched_on: null, section: "dairy", ...over });
const known = (over: Partial<Known> = {}): Known => ({ ticked: [], atHome: [], mark: () => undefined, today: TODAY, ...over });
const brief = (lines: ReviewLine[], k: Known) => sortLines(lines, k).map((s) => [s.row.name, s.group, s.into, s.rows]);

test("each kind of line goes to its group, and is ticked or not", () => {
  const k = known({ ticked: ticked("milk", "Candles"), atHome: toPackLines([pack("Butter", "2027-03-01")]) });
  const [candles] = k.ticked.filter((l) => l.name === "Candles");
  expect(brief([line("Milk"), line("Butter"), line("Eggs"), line("Soap", { food: false }), line("Candles", { line: undefined, ticked: candles })], k)).toEqual([
    ["Milk", "list", true, ["t0"]],
    ["Butter", "home", false, []],
    ["Eggs", "new", true, []],
    ["Soap", "notFood", false, []],
    ["Candles", "left", true, ["t1"]],
  ]);
});

test("a pack counts as just arrived for 3 days, also over the end of a month", () => {
  for (const [since, group] of [["2027-02-27", "home"], ["2027-02-26", "new"], ["2027-03-02", "home"]])
    expect(sortLines([line("Milk")], known({ atHome: toPackLines([pack("Milk", since)]) }))[0].group, since).toBe(group);
});

test("two lines of one product do not both take the same rows or the same pack", () => {
  expect(brief([line("Milk"), line("Milk")], known({ ticked: ticked("Milk") }))).toEqual([
    ["Milk", "list", true, ["t0"]],
    ["Milk", "new", true, []],
  ]);
  const home = toPackLines([pack("Milk", TODAY)]);
  expect(sortLines([line("Milk"), line("Milk")], known({ atHome: home })).map((s) => s.group)).toEqual(["home", "new"]);
});

test("the group's word beats the receipt, and what is said here beats both", () => {
  const mark = (name: string) => (name === "Wax" ? false : name === "Soap" ? true : undefined);
  const groups = (l: ReviewLine) => sortLines([l], known({ mark }))[0].group;
  expect(groups(line("Wax"))).toBe("notFood");
  expect(groups(line("Soap", { food: false }))).toBe("new");
  expect(groups(line("Wax", { said: true }))).toBe("new");
  expect(groups(line("Soap", { said: false }))).toBe("notFood");
});

test("a corrected name is sorted by the new name", () => {
  const k = known({ ticked: ticked("Oat milk") });
  expect(sortLines([line("Milk")], k)[0].group).toBe("new");
  expect(sortLines([line("Milk", { name: "oat  MILK" })], k)[0]).toMatchObject({ group: "list", rows: ["t0"] });
  // "Not food" was said about what the receipt was read as, not about this.
  expect(sortLines([line("Soap", { food: false, name: "Soup" })], k)[0].group).toBe("new");
});

test("a tick by hand stays", () => {
  const k = known({ atHome: toPackLines([pack("Butter", TODAY)]) });
  expect(brief([line("Butter", { into: true }), line("Eggs", { into: false })], k).map((r) => r[2])).toEqual([true, false]);
});

test("what was ticked and is not on the receipt, one line of it for each that is", () => {
  const list = ticked("Milk", "Bread", "Eggs");
  expect(notOnReceipt([line("MILK"), line("Salt")], list).map((l) => l.name)).toEqual(["Bread", "Eggs"]);
  expect(notOnReceipt([], list)).toHaveLength(3);
});

test("what is sent: the ticked lines, their rows, and only what somebody chose", () => {
  const k = known({ ticked: ticked("Milk", "Bread") });
  const values = (r: ReviewLine) => ({ name: r.name, amount_milli: null, unit: "" as const, best_before: null, place: r.name === "Milk" ? ("freezer" as const) : undefined });
  const sorted = sortLines([line("Milk", { line: 3 }), line("Bread", { line: 4, into: false }), line("Wax", { line: 5, food: false, said: true })], k);
  const put = [
    { item: "i-Milk", items: ["t0"], name: "Milk", amount_milli: null, unit: "", best_before: null, place: "freezer", line: 3 },
    { item: "i-Wax", items: [], name: "Wax", amount_milli: null, unit: "", best_before: null, food: true, line: 5 },
  ];
  expect(confirmBody(sorted, values, TODAY, false)).toEqual({ on: TODAY, put, finish: [] });
  // At the end of a shopping the bread leaves the list, although it does not go into the pantry.
  expect(confirmBody(sorted, values, TODAY, true)).toEqual({ on: TODAY, put, finish: ["t1"] });
});
