// Ticket 082: the words of a trip's summary, what hiding takes out of them, and the table's order.
import { localToday } from "./dates";
import { dismissFinished, finishedDismissed, isFinished } from "./trip";
import { comparedMoney, insightsLink, maskNames, personalBudgets, rangeText, readTripSort, sortTrips, summaryModel, tripSortParam, type Shown, type TripSort } from "./tripSummary";
import { compare, compared, summary } from "./tripSummary.fixture";
import { reviewFileName } from "./yearReview";

const CTX = { name: "Bea and Ann in Rome", me: 1, solo: false };
const ALL: Shown = { amounts: true, names: true };
const show = (over = {}, shown: Shown = ALL, ctx = CTX) => summaryModel(summary(over), ctx, shown);
const section = (m: ReturnType<typeof show>, key: string) => m.sections.find((s) => s.key === key);

/** Every string anywhere in a model. */
function strings(value: unknown): string[] {
  if (typeof value === "string") return [value];
  if (value && typeof value === "object") return Object.values(value).flatMap(strings);
  return [];
}

test("the date of the phone decides whether a trip is finished", () => {
  // 19 December 22:30 UTC is 23:30 in Rome, still the last day, and 05:30 on the 20th in Bangkok.
  const moment = new Date("2026-12-19T22:30:00Z");
  const before = process.env.TZ;
  const finished = (zone: string) => {
    process.env.TZ = zone;
    return isFinished(summary().finished_from, localToday(moment));
  };
  try {
    expect([finished("Europe/Rome"), finished("Asia/Bangkok")]).toEqual([false, true]);
  } finally {
    process.env.TZ = before;
  }
  expect(isFinished(null, "2030-01-01")).toBe(false);
});

test("dismissing holds for one person, one group and one end", () => {
  window.localStorage.clear();
  dismissFinished(7, 1, "2026-12-20");
  expect(finishedDismissed(7, 1, "2026-12-20")).toBe(true);
  expect(finishedDismissed(7, 1, "2026-12-28")).toBe(false); // a new expense moved the end
  expect(finishedDismissed(7, 2, "2026-12-20")).toBe(false);
  expect(finishedDismissed(null, 1, "2026-12-20")).toBe(false);
});

describe("the sentences", () => {
  test("the head", () => {
    const m = show();
    expect(m.title).toBe("Trip summary – Bea and Ann in Rome");
    expect(m.until).toBe("10 – 19 Dec 2026 · 10 days");
    expect(m.headline).toBe("The trip cost 1,011.00 EUR, 101.10 a day.");
    expect(m.compare).toBe("33.70 per person per day. 11.00 (1%) over the budget of 1,000.00.");
  });

  test.each([
    ["one day", { first: "2026-12-10", last: "2026-12-10", days: 1 }, "10 Dec 2026 · 1 day"],
    ["days counted from expenses", { end_date: null }, "10 – 19 Dec 2026 · 10 days. Counted from the first to the last daily expense."],
  ])("dates: %s", (_, over, text) => {
    expect(show(over).until).toBe(text);
  });

  test("ranges over months and years", () => {
    expect(rangeText("2026-11-28", "2026-12-02")).toBe("28 Nov – 2 Dec 2026");
    expect(rangeText("2026-12-28", "2027-01-02")).toBe("28 Dec 2026 – 2 Jan 2027");
  });

  test.each([
    [0, "33.70 per person per day. Exactly the budget."],
    [2500, "33.70 per person per day. 25.00 (3%) under the budget of 1,000.00."],
  ])("budget with %i left", (left_cents, text) => {
    const [whole] = summary().budgets;
    expect(show({ budgets: [{ ...whole, left_cents }] }).compare).toBe(text);
  });

  test("without a budget nothing is said about one", () => {
    expect(show({ budgets: [] }).compare).toBe("33.70 per person per day.");
  });

  test("the sections, in the ticket's order", () => {
    const m = show();
    expect(m.sections.map((s) => s.key)).toEqual(["parts", "categories", "people", "day", "expenses"]);
    expect(section(m, "parts")?.rows.map((r) => [r.label, r.value, r.note])).toEqual([
      ["Paid in advance", "500.00", "49%"],
      ["On the spot", "511.00", "51% · 51.10 a day"],
    ]);
    expect(section(m, "day")?.rows[0]).toMatchObject({ label: "10 Dec 2026", value: "240.00" });
    expect(section(m, "day")?.sentence).toBe("200.00 of it was paid in advance.");
  });

  test("who counts is said, and somebody without a share is named", () => {
    const people = section(show(), "people");
    expect(people?.sentence).toBe("3 people, each counted for all 10 days. Dan has no share in any expense and is not counted.");
    expect(people?.rows.map((r) => [r.label, r.value, r.note])).toEqual([
      ["Ann", "488.84", "48.88 a day · Paid 1,011.00 · Share in 12 of 12 expenses"],
      ["Bea Rossi", "488.83", "48.88 a day · Paid 0.00 · Share in 12 of 12 expenses"],
      ["Carl", "33.33", "3.33 a day · Paid 0.00 · Share in 1 of 12 expenses"],
    ]);
  });

  test("alone there is no comparison with others", () => {
    const [ann] = summary().people;
    const m = show({ people: [ann], people_count: 1, per_person_day_cents: 10110, budgets: [] }, ALL, { ...CTX, solo: true });
    expect(m.compare).toBe("");
    expect(section(m, "people")).toBeUndefined();
  });

  test("parts without content are left out", () => {
    const m = show({ advance_cents: 0, days: 1, last: "2026-12-10", top_expenses: [] });
    expect(m.sections.map((s) => s.key)).toEqual(["categories", "people"]);
    expect(m.headline).toBe("The trip cost 1,011.00 EUR.");
  });
});

describe("hidden", () => {
  const AMOUNT = /\d[.,]\d{2}(?!\d)|\d[.,]\d{3}/;
  const NAMES = /bea|rossi|carl|dan\b/i;
  const everything = (shown: Shown) => {
    const m = show({}, shown);
    return [...strings(m), reviewFileName(m)].join("\n");
  };

  test("each choice takes out what it says and nothing else", () => {
    const [both, amounts, names, neither] = [
      everything({ amounts: false, names: false }),
      everything({ amounts: false, names: true }),
      everything({ amounts: true, names: false }),
      everything(ALL),
    ];
    for (const text of [both, amounts]) expect(text).not.toMatch(AMOUNT);
    for (const text of [both, names]) expect(text).not.toMatch(NAMES);
    // The patterns do find them where they are.
    for (const text of [names, neither]) expect(text).toMatch(AMOUNT);
    for (const text of [amounts, neither]) expect(text).toMatch(NAMES);
  });

  test("other people are numbered, I stay, and the expenses show their category", () => {
    const m = show({}, { amounts: false, names: false });
    expect(m.title).toBe("Trip summary – … and Ann in Rome");
    expect(m.headline).toBe("Every figure is a share of what the trip cost.");
    expect(m.compare).toBe("1% over the budget.");
    expect(section(m, "people")?.rows.map((r) => [r.label, r.value])).toEqual([
      ["Ann", "48%"],
      ["Person 1", "48%"],
      ["Person 2", "3%"],
    ]);
    expect(section(m, "people")?.sentence).toContain("1 person has no share");
    // 200.00 of that day's 240.00; the day itself is 240.00 of the trip's 1,011.00.
    expect(section(m, "day")).toMatchObject({ sentence: "83% of it was paid in advance.", rows: [{ value: "24%" }] });
    expect(section(m, "expenses")?.rows.map((r) => r.label)).toEqual(["Plane", "Hotel", "Dining out", "Gifts", "…'s classes"]);
  });

  test("a personal budget is on the page and in no model", () => {
    expect(personalBudgets(summary())).toEqual([{ key: 1, label: "My budget", text: "543.21 planned, 488.84 spent: 54.37 under" }]);
    expect(everything(ALL)).not.toContain("543.21");
    expect(everything(ALL)).not.toContain("54.37");
  });

  test.each([
    ["Beach day with BEA", ["Bea"], "Beach day with …"],
    ["Zoë’s birthday", ["zoe"], "…’s birthday"],
    ["Anne and Marie", ["Anne-Marie"], "… and …"],
    ["Plan B with Bo", ["Bo B"], "Plan B with …"],
    ["Dinner X", ["x"], "Dinner …"],
    ["Rome", [], "Rome"],
  ])("maskNames: %s", (text, names, out) => {
    expect(maskNames(text, names)).toBe(out);
  });
});

test("the way to Insights shows the same expenses", () => {
  expect(insightsLink(4, summary(), true)).toBe("/g/4/insights?scope=group&view=range&from=2026-11-20&to=2026-12-19");
  expect(insightsLink(4, summary(), false)).toBe("/g/4/insights?scope=group&view=year&period=2026");
  expect(insightsLink(4, summary({ to: "2027-01-05" }), false)).toContain("view=range");
});

describe("compare", () => {
  const order = (sort: TripSort) => sortTrips(compare().trips.slice(0, 3), sort).map((t) => t.name);

  test("amounts are ordered in one currency, and a missing one is last both ways", () => {
    expect(order({ id: "total", dir: "desc" })).toEqual(["Rome", "Tokyo", "Baku"]);
    expect(order({ id: "total", dir: "asc" })).toEqual(["Tokyo", "Rome", "Baku"]);
    expect(order({ id: "perDay", dir: "desc" })).toEqual(["Rome", "Tokyo", "Baku"]);
  });

  test("every other column", () => {
    expect(order({ id: "dates", dir: "desc" })).toEqual(["Rome", "Tokyo", "Baku"]);
    expect(order({ id: "days", dir: "asc" })).toEqual(["Baku", "Tokyo", "Rome"]);
    expect(order({ id: "people", dir: "desc" })).toEqual(["Rome", "Baku", "Tokyo"]);
    expect(order({ id: "trip", dir: "asc" })).toEqual(["Baku", "Rome", "Tokyo"]);
  });

  test("the sort in the address", () => {
    for (const sort of [{ id: "total", dir: "desc" }, { id: "trip", dir: "asc" }] as TripSort[]) expect(readTripSort(new URLSearchParams({ sort: tripSortParam(sort) }))).toEqual(sort);
    expect(readTripSort(new URLSearchParams("sort=nonsense"))).toEqual({ id: "dates", dir: "desc" });
  });

  test("the amount in the table's currency stands beside a foreign one", () => {
    const [, tokyo, baku] = compare().trips;
    expect(comparedMoney(compared(), "total_cents", "EUR")).toEqual({ own: "1,011.00 EUR", same: null });
    expect(comparedMoney(tokyo, "total_cents", "EUR")).toEqual({ own: "4,600.00 JPY", same: "≈ 25.00 EUR" });
    expect(comparedMoney(baku, "per_person_day_cents", "EUR")).toEqual({ own: "225.00 AZN", same: "no rate to EUR" });
  });
});
