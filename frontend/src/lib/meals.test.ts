// Ticket 096: words, the shopping list and "We cooked this", without a page. And the date rule the server shares (096_use_by.json).
import { readFileSync } from "node:fs";
import path from "node:path";

import { choicesText, cookedBody, dayText, language, leftOutText, minutesText, planDays, reason, storeChoices, storedChoices, toBuy, usedLines, type Ingredient, type Meal, type Use } from "./meals";
import { addDays, useBy, type Typical } from "./pantry";

const TODAY = "2027-01-02";
const ing = (name: string, over: Partial<Ingredient> = {}): Ingredient => ({ name, word: name, amount_milli: null, unit: "", result: "home", lacks_milli: null, lacks_unit: "", kept_for: "", ...over });
const use = (name: string, over: Partial<Use> = {}): Use => ({ name, packs: [`p-${name}`], need_milli: null, have_milli: null, unit: "", ...over });
const meal = (over: Partial<Meal> = {}): Meal => ({
  uid: "m",
  title: "Penne",
  minutes: 20,
  people: 2,
  nearest: false,
  favourite: false,
  not_this: false,
  times_cooked: 0,
  last_cooked_on: null,
  can_cook: true,
  missing: 0,
  forbidden: "",
  soon: [],
  ingredients: [],
  uses: [],
  steps: ["Cook."],
  ...over,
});

test("the reason is made from our own dates", () => {
  const soon = (date: string, estimate = false, name = "Spinach") => ({ name, date, estimate });
  expect(reason(meal({ soon: [soon("2027-01-03")] }), TODAY)).toBe("Uses Spinach (best before tomorrow)");
  expect(reason(meal({ soon: [soon("2027-01-02"), soon("2027-01-04", true, "Yogurt")] }), TODAY)).toBe("Uses Spinach (best before today) and Yogurt (estimate: about 4 Jan)");
  expect(reason(meal(), TODAY)).toBe("Everything is at home");
  expect(reason(meal({ missing: 1 }), TODAY)).toBe("1 thing to buy");
  expect(reason(meal({ missing: 3 }), TODAY)).toBe("3 things to buy");
});

test("only what is lacking goes on the list, once, and not what is there already", () => {
  const m = meal({
    ingredients: [
      ing("Penne", { result: "short", lacks_milli: 200_000, lacks_unit: "g" }),
      ing("penne", { result: "short" }),
      ing("Cream", { result: "missing", lacks_milli: 100_000, lacks_unit: "ml" }),
      ing("Ham", { result: "missing" }),
      ing("Rice", { result: "kept", kept_for: "Risotto" }),
      ing("Salt", { result: "basic" }),
      ing("Spinach"),
    ],
  });
  expect(toBuy(m, ["ham"])).toEqual([
    { name: "Penne", amount_milli: 200_000, unit: "g" },
    { name: "Cream", amount_milli: 100_000, unit: "ml" },
    { name: "Rice", amount_milli: null, unit: "" },
  ]);
  expect(toBuy(m, ["Penne", "CREAM", "Ham", "Rice"])).toEqual([]);
});

test("what was used is sent as it was corrected", () => {
  const m = meal({
    times_cooked: 3,
    uses: [use("Penne", { need_milli: 300_000, have_milli: 1_000_000, unit: "g" }), use("Milk", { need_milli: 2_000_000, have_milli: 1_500_000, unit: "ml" }), use("Rice"), use("Spinach"), use("Butter")],
  });
  const lines = usedLines(m);
  // Never more than there is.
  expect(lines.map((l) => [l.amount, l.typed, l.left])).toEqual([["300", "g", "still"], ["1.5", "l", "still"], [undefined, "piece", "still"], [undefined, "piece", "still"], [undefined, "piece", "still"]]);
  lines[0].amount = "0,25";
  lines[0].typed = "kg";
  lines[2].left = "little";
  lines[3].left = "none";
  expect(cookedBody(m, lines, TODAY)).toEqual({
    after: 3,
    on: TODAY,
    used: [
      { packs: ["p-Penne"], amount_milli: 250_000, unit: "g" },
      { packs: ["p-Milk"], amount_milli: 1_500_000, unit: "ml" },
      { packs: ["p-Rice"], left: "little" },
      { packs: ["p-Spinach"], left: "none" },
    ],
  });
  for (const nothing of ["", "0", "0,0", " "]) {
    lines[0].amount = nothing;
    expect((cookedBody(m, lines, TODAY) as { used: unknown[] }).used).toHaveLength(3);
  }
  lines[0].amount = "some";
  expect(cookedBody(m, lines, TODAY)).toEqual({ wrong: "Penne" });
});

test("why ideas were left out", () => {
  const none = { never: [], not_this: 0, time: 0, missing: 0, same: 0 };
  expect(leftOutText(none)).toBe("");
  expect(leftOutText({ ...none, same: 2 })).toBe("");
  expect(leftOutText({ ...none, never: [{ name: "nuts", meals: 1 }], missing: 2, time: 1, not_this: 1 })).toBe("Left out: 1 meal with nuts, 2 meals that need more than that, 1 meal that takes longer and 1 meal you did not want.");
});

test("choices are remembered per group, and nonsense is not", () => {
  localStorage.clear();
  const start = { people: 2, meal: "dinner", minutes: 30, buy: 0 };
  expect(storedChoices(1)).toEqual(start);
  storeChoices(1, { people: 5, meal: "lunch", minutes: null, buy: 3 });
  expect(storedChoices(1)).toEqual({ people: 5, meal: "lunch", minutes: null, buy: 3 });
  expect(storedChoices(2)).toEqual(start);
  for (const broken of ["{", "null", '{"people":99,"meal":"brunch","minutes":7,"buy":1}', "[]"]) {
    localStorage.setItem("sharelo.meals.1", broken);
    expect(storedChoices(1)).toEqual(start);
  }
});

test.each([["it-IT", "it"], ["en", "en"], ["DE-ch", "de"], ["gsw-CH", "gsw"], ["", "en"], ["x-klingon", "en"], ["italian", "en"]])("the language of %s is %s", (browser, sent) => {
  expect(language(browser)).toBe(sent);
});

test("days and times in words", () => {
  expect(planDays("2026-12-29")).toEqual(["2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04"]);
  expect([TODAY, "2027-01-03", "2027-01-04", "2027-01-01"].map((d) => dayText(d, TODAY))).toEqual(["Today", "Tomorrow", "Monday, 4 Jan", "Friday, 1 Jan"]);
  expect([5, 60, 90, 120].map(minutesText)).toEqual(["5 min", "1 h", "1 h 30 min", "2 h"]);
  expect(choicesText({ people: 3, meal: "lunch", minutes: null, buy: 3 })).toBe("Lunch for 3, any time, up to 3 to buy");
});

// The same cases run against the server: backend/tests/test_meals_words.py.
const CASES = JSON.parse(readFileSync(path.resolve(__dirname, "../../../backend/tests/fixtures/096_use_by.json"), "utf8"));
const TYPICAL: Typical[] = [
  { section: "produce", fridge: 7, freezer: 240, cupboard: 7, opened: 3 },
  { section: "bakery", fridge: 7, freezer: 90, cupboard: 4, opened: 4 },
  { section: "dairy", fridge: 14, freezer: 90, cupboard: 14, opened: 4 },
  { section: "meat", fridge: 2, freezer: 120, cupboard: 2, opened: 2 },
  { section: "frozen", fridge: 1, freezer: 180, cupboard: 1, opened: 1 },
];
test.each<[string, Record<string, never>]>(CASES.map((c: { name: string }) => [c.name, c]))("the date of a pack: %s", (_, c) => {
  const { section, place, best_before, since, opened_on, expected } = c;
  const day = (n: number | null) => (n === null ? null : addDays(TODAY, n));
  const pack = { section, place, best_before: day(best_before), since: day(since)!, opened_on: day(opened_on) };
  const wanted = expected as { date: number; estimate: boolean } | null;
  expect(useBy(pack, TYPICAL)).toEqual(wanted && { date: day(wanted.date), estimate: wanted.estimate });
});
