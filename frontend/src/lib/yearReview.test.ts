import { maskAmounts, noCompareText, reviewFileName, reviewModel, share, shareParts, type ReviewContext, type YearReview } from "./yearReview";
import { REPORT } from "./yearReview.fixture";

const CTX: ReviewContext = { name: "Home", home: true, person: null, solo: false };
const show = (over: Partial<YearReview> = {}, ctx: Partial<ReviewContext> = {}, amounts = true) => reviewModel({ ...REPORT, ...over }, { ...CTX, ...ctx }, { amounts });
const section = (m: ReturnType<typeof show>, key: string) => m.sections.find((s) => s.key === key);
const none = { compare: null, grew: [], shrank: [] };

describe("sentences", () => {
  test("the year, its average and the change against the year before", () => {
    const m = show();
    expect(m.headline).toBe("Together you spent 7,800.00 EUR in 2025, about 650.00 a month.");
    expect(m.compare).toBe("That is 600.00 (7%) less than in 2024.");
    expect(m.until).toBeNull();
    expect(show({}, { person: "Ann" }).headline).toMatch(/^Ann spent /);
    expect(show({}, { solo: true }).headline).toMatch(/^You spent /);
  });

  test("a running year says until when and compares the same days", () => {
    const m = show({ running: true, until: "2025-10-24" });
    expect(m.until).toBe("2025 so far, until 24 October");
    expect(m.headline).toContain("in 2025 so far, about");
    expect(m.compare).toBe("That is 600.00 (7%) less than in the same days of 2024.");
    expect(section(m, "changes")?.title).toBe("Compared with the same days of 2024");
    expect(section(m, "months")?.rows).toHaveLength(10); // no empty columns for months to come
  });

  test.each([
    ["starts_later", "2024-03-14", "2024 starts on 14 March, so there is no comparison."],
    ["empty", "2022-01-05", "Nothing was spent in 2024, so there is no comparison."],
    ["first_year", "2025-01-03", "There is no earlier year to compare with."],
  ] as const)("no comparison because of %s is a sentence without a percentage", (reason, first, text) => {
    const m = show({ ...none, no_compare: { reason, first } });
    expect(m.compare).toBe(text);
    expect(m.compare).not.toContain("%");
    expect(section(m, "changes")).toBeUndefined();
  });

  test("a year that starts late says what the average is counted over", () => {
    const m = show({ ...none, no_compare: { reason: "first_year", first: "2025-03-14" } });
    expect(m.headline).toContain("counted over 12 months; the first expense is from 14 March.");
    expect(noCompareText({ ...REPORT })).toBe("");
  });

  test("months, trips, shops and biggest expenses name their first", () => {
    const m = show();
    expect(section(m, "months")?.sentence).toBe("Highest in December (1,200.00), lowest in January (100.00).");
    expect(section(m, "trips")?.sentence).toBe("2 trips, 1,012.40 together. Oslo cost most.");
    expect(section(m, "trips")?.rows[1].note).toBe("1 day · 612.40 a day");
    expect(section(m, "shops-visits")?.sentence).toBe("You went most often to Bar Luce: 24 visits. Trips not included.");
    expect(section(m, "expenses")?.sentence).toBe("The biggest was Gift 50.00 on 22 March.");
    expect(section(m, "expenses")?.rows[1].label).toBe("Bus/train"); // an empty description
  });

  test("the running year adds today's active rules", () => {
    const m = show({ subscriptions: { per_year_cents: 21588, count: 3 } });
    expect(section(m, "recurring")?.sentence).toBe("Recurring rules cost 3,588.00, 46% of the year. 3 active rules come to 215.88 a year.");
  });
});

describe("what is left out", () => {
  test("a section without data is not in the model", () => {
    const m = show({ ...none, trips: [], top_trip: null, shops_by_money: [], shops_by_visits: [], fixed_cents: 0, people: [], top_expenses: [] });
    expect(m.sections.map((s) => s.key)).toEqual(["months", "categories"]);
  });

  test("with every kind of data every section is there, in the ticket's order", () => {
    expect(show().sections.map((s) => s.key)).toEqual(["months", "categories", "changes", "people", "trips", "shops-money", "shops-visits", "recurring", "expenses"]);
  });

  test("a year without spending has no section and no comparison", () => {
    const m = show({ total_cents: 0 }, { person: "Bea" });
    expect([m.headline, m.compare, m.sections]).toEqual(["Nothing for Bea in 2025.", "", []]);
  });
});

describe("changes never pretend a percentage", () => {
  test("a new category is new, a gone one is gone, the rest have a percentage", () => {
    const rows = section(show(), "changes")?.rows.map((r) => [r.label, r.value, r.note]);
    expect(rows).toEqual([
      ["Life", "+1,275.00", "new"],
      ["Home", "+300.00", "+8%"],
      ["Utilities", "−987.65", "none this year"],
      ["Food and drink", "−875.00", "−25%"],
    ]);
  });

  test("Shared and Personal add up to the person's share", () => {
    // Bea of the e2e fixture: 50.43 % = 49.57 + 0.86, which rounded apart would read 50 + 1.
    expect([share(881556, 1748118), ...shareParts([866556, 15000], 1748118)]).toEqual(["50%", "49%", "1%"]);
    expect(shareParts([100, 200], 300)).toEqual(["33%", "67%"]);
    expect(shareParts([99999, 1], 100000)).toEqual(["100%", "<1%"]);
    expect(shareParts([0, 0], 10)).toEqual(["0%", "0%"]);
  });

  test("a small share is never 0%", () => {
    expect([share(1, 100000), share(0, 5), share(5, 0), share(50, 100)]).toEqual(["<1%", "0%", "0%", "50%"]);
  });
});

/** Every string anywhere in a model. */
function strings(value: unknown): string[] {
  if (typeof value === "string") return [value];
  if (value && typeof value === "object") return Object.values(value).flatMap(strings);
  return [];
}
const AMOUNT = /\d[.,]\d{2}(?!\d)|\d[.,]\d{3}|\dk\b/;

describe("hidden amounts", () => {
  const over = { subscriptions: { per_year_cents: 21588, count: 3 } };

  test("no string of the model holds an amount", () => {
    for (const extra of [{}, { ...none, no_compare: { reason: "starts_later" as const, first: "2024-03-14" } }]) {
      const m = show({ ...over, ...extra }, { name: "Flat 1,200.00", person: null }, false);
      expect(strings({ ...m, file: reviewFileName(m) }).filter((s) => AMOUNT.test(s))).toEqual([]);
    }
  });

  test("with amounts the same scan finds them, so it can fail", () => {
    expect(strings(show(over)).filter((s) => AMOUNT.test(s)).length).toBeGreaterThan(20);
  });

  test("the figures become shares and names lose their typed amounts", () => {
    const m = show(over, {}, false);
    expect(m.headline).toBe("Every figure is a share of what was spent in 2025.");
    expect(m.compare).toBe("That is 7% less than in 2024.");
    expect(section(m, "categories")?.rows.map((r) => r.value)).toEqual(["50%", "34%", "16%"]);
    expect(section(m, "changes")?.rows.map((r) => r.value)).toEqual(["new", "+8%", "none this year", "−25%"]);
    expect(section(m, "trips")?.rows[0]).toMatchObject({ label: "Rome, … budget", note: "4 days" });
    expect(section(m, "expenses")?.rows[0].label).toBe("Gift …");
  });

  test.each(["Gift 50.00", "€200 deposit", "deposit 200 €", "200 EUR back", "EUR 200 back", "Rent 1.250,00", "TV 1,299", "30 euros", "12,5 CHF"])("masks the amount in %s", (text) => {
    expect(maskAmounts(text)).toMatch(/…/);
    expect(maskAmounts(text)).not.toMatch(/\d/);
  });

  test.each(["Room 12", "7 Eleven", "Route 66", "Christmas 2025", "Pizza x3"])("keeps %s", (text) => {
    expect(maskAmounts(text)).toBe(text);
  });

  test("masks the group's own currency code", () => {
    expect(maskAmounts("40 VND", "VND")).toBe("…");
    expect(maskAmounts("40 VND")).toBe("40 VND");
  });
});

test("the file is named after the year and the group", () => {
  expect(reviewFileName(show())).toBe("year-in-review-2025-home.png");
});
