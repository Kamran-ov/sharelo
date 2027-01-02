import type { GroupListRow } from "../api";
import {
  activeFilterCount,
  applyGroupFilters,
  groupFiltersQuery,
  kindTag,
  NO_FILTERS,
  organise,
  parseGroupFilters,
  settledByYear,
  sortRows,
  yearOptions,
  type GroupFilters,
} from "./groupList";

function row(over: Partial<GroupListRow>): GroupListRow {
  return {
    id: 1,
    name: "G",
    currency: "EUR",
    is_main: false,
    link_active: true,
    is_solo: false,
    kind: "other",
    pantry_on: false,
    member_count: 2,
    my_net_cents: 0,
    last_activity: null,
    first_date: null,
    last_date: null,
    years: [],
    settled: true,
    has_my_personal: false,
    hidden_for_me: false,
    section: "settled",
    ...over,
  };
}

const HOME = row({ id: 1, name: "Casa", is_main: true, kind: "home", years: [2024, 2025, 2026], settled: false, section: "main", last_activity: "2026-12-01" });
const LISBON = row({ id: 2, name: "Lisbon", kind: "trip", years: [2025], settled: true, section: "settled", last_activity: "2025-05-04" });
const ROME = row({ id: 3, name: "Rome", kind: "trip", years: [2025, 2026], settled: false, section: "active", last_activity: "2026-01-10" });
const FLAT = row({ id: 4, name: "Flat share", kind: "other", years: [2025], settled: true, section: "settled", has_my_personal: true, last_activity: "2025-11-30" });
const OSLO = row({ id: 5, name: "Oslo", kind: "trip", years: [2024], settled: true, section: "hidden", hidden_for_me: true, last_activity: "2024-08-01" });
const ROWS = [OSLO, FLAT, ROME, LISBON, HOME];
const ids = (rows: { id: number }[]) => rows.map((r) => r.id).sort((a, b) => a - b);
const f = (over: Partial<GroupFilters>): GroupFilters => ({ ...NO_FILTERS, ...over });

describe("filters", () => {
  test("test filters combine: type + year + status", () => {
    // each alone (the main group always stays)
    expect(ids(applyGroupFilters(ROWS, f({ kind: "trip" })))).toEqual([1, 2, 3, 5]);
    expect(ids(applyGroupFilters(ROWS, f({ year: 2025 })))).toEqual([1, 2, 3, 4]);
    expect(ids(applyGroupFilters(ROWS, f({ status: "settled" })))).toEqual([1, 2, 4, 5]);
    // two and three together: AND, not OR
    expect(ids(applyGroupFilters(ROWS, f({ kind: "trip", year: 2025 })))).toEqual([1, 2, 3]);
    expect(ids(applyGroupFilters(ROWS, f({ kind: "trip", year: 2025, status: "settled" })))).toEqual([1, 2]);
    expect(ids(applyGroupFilters(ROWS, f({ kind: "trip", year: 2025, status: "open" })))).toEqual([1, 3]);
    expect(ids(applyGroupFilters(ROWS, f({ kind: "other", year: 2024, status: "settled" })))).toEqual([1]);
  });

  test("has my personal expenses keeps only those", () => {
    expect(ids(applyGroupFilters(ROWS, f({ personal: true })))).toEqual([1, 4]);
  });

  test("main group survives every filter and both sorts", () => {
    const none = f({ q: "zzz", kind: "trip", year: 1999, status: "settled", personal: true });
    expect(ids(applyGroupFilters(ROWS, none))).toEqual([1]);
    for (const sort of ["activity", "name"] as const) {
      expect(organise(ROWS, none, sort).main.map((g) => g.id)).toEqual([1]);
      expect(organise(ROWS, NO_FILTERS, sort).main.map((g) => g.id)).toEqual([1]);
    }
  });

  test("name search folds case and accents and needs every word", () => {
    const cafe = row({ id: 9, name: "Café Zürich", section: "active" });
    expect(applyGroupFilters([cafe], f({ q: "cafe" }))).toHaveLength(1);
    expect(applyGroupFilters([cafe], f({ q: "ZURICH café" }))).toHaveLength(1);
    expect(applyGroupFilters([cafe], f({ q: "cafe bern" }))).toHaveLength(0);
  });

  test("URL round trip, and junk values are ignored", () => {
    const all = f({ q: "rome", kind: "trip", year: 2025, status: "open", personal: true });
    expect(parseGroupFilters(groupFiltersQuery(all))).toEqual(all);
    expect(groupFiltersQuery(NO_FILTERS).toString()).toBe("");
    expect(parseGroupFilters(new URLSearchParams("kind=boat&year=25&status=x&personal=yes"))).toEqual(NO_FILTERS);
    expect(activeFilterCount(all)).toBe(4);
  });

  test("year options are every year once, newest first", () => {
    expect(yearOptions(ROWS)).toEqual([2026, 2025, 2024]);
  });
});

describe("sections and sort", () => {
  test("rows go to the server's section", () => {
    const parts = organise(ROWS, NO_FILTERS, "activity");
    expect(ids(parts.main)).toEqual([1]);
    expect(ids(parts.active)).toEqual([3]);
    expect(ids(parts.settled)).toEqual([2, 4]);
    expect(ids(parts.hidden)).toEqual([5]);
  });

  test("sort by activity puts the newest first and groups without activity last", () => {
    const none = row({ id: 8, name: "Aaa", last_activity: null });
    expect(sortRows([LISBON, none, FLAT], "activity").map((g) => g.id)).toEqual([4, 2, 8]);
    expect(sortRows([LISBON, none, FLAT], "name").map((g) => g.name)).toEqual(["Aaa", "Flat share", "Lisbon"]);
  });

  test("settledByYear only above 10 groups, newest year first, no activity last", () => {
    const ten = Array.from({ length: 10 }, (_, i) => row({ id: 10 + i, last_activity: "2025-01-01" }));
    expect(settledByYear(ten)).toEqual([{ year: null, rows: ten }]);
    const eleven = [...ten, row({ id: 30, last_activity: "2024-03-03" }), row({ id: 31, last_activity: null })];
    expect(settledByYear(eleven).map((b) => [b.year, b.rows.length])).toEqual([
      ["2025", 10],
      ["2024", 1],
      ["No activity", 1],
    ]);
  });

  test("type tag: none for the main group, Home for any other home group", () => {
    expect(kindTag(HOME)).toBeNull();
    expect(kindTag(row({ kind: "home" }))).toBe("Home");
    expect(kindTag(LISBON)).toBe("Trip");
  });
});
