// Ticket 081: the words of the trip card, and whose "today" it is. Runs in a fork: it changes TZ.
import { localToday } from "./dates";
import { centsToInput } from "./money";
import { AMOUNT_HINT, changes, datesText, dayOf, draftOf, ERRORS, facts, firstView, headline, planText, subLines, viewLabel, type TripDay } from "./trip";
import { day, mine, noBudget, nothingSet, trip, view } from "./trip.fixture";

test("test_the_date_of_the_phone_decides", () => {
  // KEY 4: 14 December 22:30 UTC is 23:30 in Rome and 05:30 on the 15th in Bangkok.
  const moment = new Date("2026-12-14T22:30:00Z");
  const before = process.env.TZ;
  const shown = (zone: string) => {
    process.env.TZ = zone;
    return dayOf(view(), localToday(moment));
  };
  try {
    expect(headline(shown("Europe/Rome") as TripDay, "EUR").text).toBe("You can still spend 30.00 EUR today");
    expect(headline(shown("Asia/Bangkok") as TripDay, "EUR").text).toBe("You can still spend 54.00 EUR today");
  } finally {
    process.env.TZ = before;
  }
});

test("a date the answer does not hold has no row", () => {
  expect(dayOf(view(), "2027-02-01")).toBeUndefined();
});

test.each<[string, Partial<TripDay>, string, boolean]>([
  ["ok", {}, "You can still spend 30.00 EUR today", false],
  ["nothing left, nothing over", { can_spend_cents: 0 }, "You can still spend 0.00 EUR today", false],
  ["over for today", { state: "over_today", can_spend_cents: null, over_cents: 4367 }, "43.67 EUR over for today", true],
  ["over budget", { state: "over_budget", can_spend_cents: null, over_cents: 1100 }, "Over budget by 11.00 EUR", true],
  ["over budget before the trip", { phase: "before", days_to_go: 3, state: "over_budget", can_spend_cents: null, over_cents: 1100 }, "Over budget by 11.00 EUR", true],
  ["no budget", noBudget, "53.00 EUR a day so far", false],
  ["no budget, first day", { ...noBudget, average_cents: null }, "18.00 EUR spent today", false],
  ["before", { phase: "before", days_to_go: 12, can_spend_cents: null }, "12 days to go", false],
  ["the day before", { phase: "before", days_to_go: 1, can_spend_cents: null }, "1 day to go", false],
  ["budget without dates", { phase: "none", can_spend_cents: null, average_cents: null }, "730.00 EUR spent", false],
])("headline: %s", (_, over, text, isOver) => {
  expect(headline(day(over), "EUR")).toEqual({ text, over: isOver });
});

test("the lines under it", () => {
  expect(subLines(day())).toEqual(["12.00 over the plan"]);
  expect(subLines(day({ local: { currency: "IDR", cents: 48000000 } }))[0]).toBe("≈ 480,000.00 IDR");
  expect(subLines(day({ state: "over_today", coming_days_cents: 3450, plan_diff_cents: 1900 }))).toEqual(["34.50 a day from tomorrow", "19.00 under the plan"]);
  expect(subLines(day({ phase: "before", coming_days_cents: 6000, plan_diff_cents: null }))).toEqual(["60.00 a day during the trip"]);
  expect(subLines(day({ state: "over_budget", coming_days_cents: null }))).toEqual([]);
  expect(planText(0)).toBe("On plan");
});

test("the figures below", () => {
  const read = (over: Partial<TripDay> = {}, v = view()) => facts(v, day(over)).map((f) => [f.label, f.value, f.note]);
  expect(read()).toEqual([
    ["Daily spending so far", "230.00", "18.00 of it today"],
    ["Total", "730.00", undefined],
    ["Average per day so far", "53.00", undefined],
    ["Days left, with today", "6", undefined],
    ["Budget", "1,000.00", undefined],
  ]);
  expect(read(noBudget, view({ budget: null })).map((f) => f[0])).toEqual(["Daily spending so far", "Total", "Days left, with today"]);
  expect(read({ later_cents: 6000 }).map((f) => f[0])).toContain("Dated later");
  expect(read({ phase: "before", before_cents: 0, today_cents: 0, average_cents: null, days_left: null, total_cents: 30000 })).toEqual([
    ["Already paid", "300.00", undefined],
    ["Budget", "1,000.00", undefined],
  ]);
  expect(read({ phase: "none", average_cents: null, days_left: null }).map((f) => f[0])).toEqual(["Total", "Budget"]);
});

test("the card starts on my figures when I have a budget, else on everyone's", () => {
  expect(firstView(trip())?.person_id).toBeNull();
  const own = mine({ budget: { id: 6, amount_cents: 1, visible_to_others: false } });
  expect(firstView(trip({ views: [view(), own] }))?.person_id).toBe(1);
  expect(firstView(nothingSet())).toBeUndefined();
  expect([view(), own, view({ person_id: 2, person_name: "Bea" })].map(viewLabel)).toEqual(["Everyone", "Me", "Bea"]);
});

test("the dates in the settings", () => {
  expect(datesText(trip())).toBe("10 Dec 2026 to 19 Dec 2026");
  expect(datesText(trip({ end_date: null }))).toBe("From 10 Dec 2026");
  expect(datesText(nothingSet())).toBe("No dates set");
});

// ---- the form ----

const draft = (t = trip(), over = {}) => ({ ...draftOf(t, centsToInput), ...over }); // money-input: as the form fills it
const send = (over: object, t = trip()) => changes(t, draft(t, over), 7);

test("saving what is there sends nothing", () => {
  expect(send({})).toEqual([]);
  expect(changes(nothingSet(), draft(nothingSet()), 7)).toEqual([]);
});

test("each change is one request", () => {
  expect(send({ end: "" })).toEqual([{ method: "PATCH", path: "/groups/7/trip/", body: { start_date: "2026-12-10", end_date: null } }]);
  expect(send({ group: "900" })).toEqual([{ method: "PATCH", path: "/groups/7/trip/budgets/5/", body: { amount_cents: 90000 } }]);
  expect(send({ group: "" })).toEqual([{ method: "DELETE", path: "/groups/7/trip/budgets/5/" }]);
  expect(send({ mine: "250,50" })).toEqual([{ method: "POST", path: "/groups/7/trip/budgets/", body: { amount_cents: 25050, person: "me", visible_to_others: false } }]);
  const own = trip({ views: [view({ budget: null }), mine({ budget: { id: 6, amount_cents: 25050, visible_to_others: false } })] });
  expect(send({ visible: true }, own)).toEqual([{ method: "PATCH", path: "/groups/7/trip/budgets/6/", body: { amount_cents: 25050, visible_to_others: true } }]);
  expect(send({ group: "10" }, own)).toEqual([{ method: "POST", path: "/groups/7/trip/budgets/", body: { amount_cents: 1000, person: "group" } }]);
});

test("what cannot be saved says why, and nothing is sent", () => {
  expect(send({ start: "" })).toBe(ERRORS.trip_needs_start);
  expect(send({ end: "2026-12-09" })).toBe(ERRORS.invalid_range);
  for (const text of ["0", "12.345", "lots"]) expect(send({ group: text, end: "" })).toBe(AMOUNT_HINT);
});
