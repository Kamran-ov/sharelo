import { localToday } from "./dates";
import { apiParams, categoryListLink, chips, fromSearch, presetRange, resultLine, toSearch, withoutChip, type Filters } from "./expenseFilters";

const names = { category: (id: number) => (id === 7 ? "Groceries" : undefined), payer: (id: number) => (id === 3 ? "Bea" : undefined) };

describe("presetRange", () => {
  it("runs in Rome, or the midnight cases below prove nothing", () => {
    expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe("Europe/Rome");
  });

  it("is the new year at 00:30 on 1 January in Rome (23:30 UTC the day before)", () => {
    const now = new Date("2025-01-01T00:30:00+01:00");
    expect(now.toISOString().slice(0, 10)).toBe("2024-12-31"); // the UTC trap
    const today = localToday(now);
    expect(today).toBe("2025-01-01");
    expect(presetRange("this_year", today)).toEqual({ from: "2025-01-01", to: "2025-12-31" });
    expect(presetRange("this_month", today)).toEqual({ from: "2025-01-01", to: "2025-01-31" });
    expect(presetRange("last_month", today)).toEqual({ from: "2024-12-01", to: "2024-12-31" });
    expect(presetRange("last_year", today)).toEqual({ from: "2024-01-01", to: "2024-12-31" });
  });

  it("is still the old year at 23:59 on 31 December", () => {
    const today = localToday(new Date("2024-12-31T23:59:00+01:00"));
    expect(presetRange("this_year", today)).toEqual({ from: "2024-01-01", to: "2024-12-31" });
    expect(presetRange("this_month", today)).toEqual({ from: "2024-12-01", to: "2024-12-31" });
    expect(presetRange("last_month", today)).toEqual({ from: "2024-11-01", to: "2024-11-30" });
  });

  it("knows February in a leap year", () => {
    expect(presetRange("this_month", "2024-02-10")).toEqual({ from: "2024-02-01", to: "2024-02-29" });
    expect(presetRange("last_month", "2025-03-10")).toEqual({ from: "2025-02-01", to: "2025-02-28" });
  });
});

describe("filters in the URL", () => {
  const full: Filters = { q: "esselunga", from: "2025-01-01", to: "2025-12-31", category: 7, merchant: "esselunga", shop: "Esselunga", payer: 3, min: 1000, max: 5000, source: "bank", home: true };

  it("round-trips through the query string", () => {
    expect(fromSearch(toSearch(full))).toEqual(full);
  });

  it("sends only what the server filters on", () => {
    const p = apiParams(full);
    expect(p.get("min_amount")).toBe("1000");
    expect(p.has("shop") || p.has("home")).toBe(false);
  });

  it("ignores malformed values", () => {
    expect(fromSearch(new URLSearchParams("from=garbage&category=x&source=revolut&min_amount=-5&q=%20%20"))).toEqual({});
  });

  it("removing one chip drops only its params", () => {
    const all = chips(full, names, "2025-06-01");
    const date = all.find((c) => c.key === "date")!;
    const rest = withoutChip(full, date);
    expect(rest.from).toBeUndefined();
    expect(rest.to).toBeUndefined();
    expect({ ...rest, from: full.from, to: full.to }).toEqual(full);
    const shop = all.find((c) => c.key === "merchant")!;
    expect(withoutChip(full, shop)).not.toHaveProperty("shop");
  });
});

describe("chips", () => {
  it("names each filter", () => {
    const labels = chips({ q: "cafe", from: "2025-01-01", to: "2025-12-31", category: 7, payer: 3, min: 1000, source: "splitwise", merchant: "esselunga", shop: "Esselunga", home: true }, names, "2027-03-03").map((c) => c.label);
    expect(labels).toEqual(["“cafe”", "Shop: Esselunga", "2025", "Groceries", "Paid by Bea", "≥ 10.00", "Splitwise", "With linked trips"]);
  });

  it("names a preset range by its preset", () => {
    expect(chips({ from: "2026-03-01", to: "2026-03-31" }, names, "2026-03-03")[0].label).toBe("This month");
    expect(chips({ from: "2025-02-03", to: "2025-04-05" }, names, "2026-03-03")[0].label).toBe("2025-02-03 – 2025-04-05");
    expect(chips({ min: 1000, max: 184020 }, names, "2026-03-03")[0].label).toBe("10.00 – 1,840.20");
  });
});

describe("resultLine", () => {
  it("counts, totals and our share", () => {
    expect(resultLine({ count: 37, total_cents: 184020, our_share_cents: 92010 })).toBe("37 expenses · 1,840.20 · our share 920.10");
    expect(resultLine({ count: 1, total_cents: 350, our_share_cents: 0 })).toBe("1 expense · 3.50 · our share 0.00");
  });
});

describe("categoryListLink", () => {
  it("opens the main group's list with the category and period", () => {
    const range = { from: "2026-11-01", to: "2026-11-30" };
    expect(categoryListLink(4, "12", range, "lines")).toBe("/g/4/expenses?from=2026-11-01&to=2026-11-30&category=12");
    expect(categoryListLink(4, 12, range, "spread")).toBe("/g/4/expenses?from=2026-11-01&to=2026-11-30&category=12&home=1");
  });
});

describe("split type filter (057)", () => {
  it("split types combine with category and date in the API query", () => {
    const f = fromSearch(new URLSearchParams("split_type=personal,equal&category=7&from=2026-10-01&to=2026-10-31"));
    expect(f).toEqual({ splitTypes: ["equal", "personal"], category: 7, from: "2026-10-01", to: "2026-10-31" });
    const p = apiParams(f);
    expect(p.get("split_type")).toBe("equal,personal");
    expect(p.get("category")).toBe("7");
    expect([p.get("from"), p.get("to")]).toEqual(["2026-10-01", "2026-10-31"]);
  });

  it("split types round-trip through the URL", () => {
    const f: Filters = { splitTypes: ["full_for_other", "shares"], q: "x" };
    expect(fromSearch(toSearch(f))).toEqual(f);
  });

  it("unknown split types are dropped", () => {
    expect(fromSearch(new URLSearchParams("split_type=half,personal,"))).toEqual({ splitTypes: ["personal"] });
    expect(fromSearch(new URLSearchParams("split_type=half"))).toEqual({});
  });

  it("split chip removes only split_type", () => {
    const f: Filters = { splitTypes: ["equal", "personal"], category: 7 };
    const chip = chips(f, names, localToday()).find((c) => c.key === "split")!;
    expect(chip.label).toBe("Split: Equal, Personal");
    expect(withoutChip(f, chip)).toEqual({ category: 7 });
  });
});
