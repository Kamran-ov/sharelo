import {
  barWidth,
  frequencyText,
  shopLink,
  subscriptionLink,
  visitsText,
  changePercent,
  compactMoney,
  compareName,
  compareOptions,
  heroSubtitle,
  isCurrentOrLater,
  monthColumns,
  monthSpan,
  paceText,
  percentOf,
  periodRange,
  readPref,
  shiftPeriod,
  tripMeta,
  writePref,
  type Period,
} from "./insights";
import { formatMoney } from "./money";

const nov: Period = { kind: "month", year: 2026, month: 11 };
const y2026: Period = { kind: "year", year: 2026, month: 11 };

test("test_period_ranges_cover_whole_months_and_years", () => {
  expect(periodRange(nov)).toEqual({ from: "2026-11-01", to: "2026-11-30" });
  expect(periodRange({ kind: "month", year: 2028, month: 2 })).toEqual({ from: "2028-02-01", to: "2028-02-29" });
  expect(periodRange(y2026)).toEqual({ from: "2026-01-01", to: "2026-12-31" });
});

test("test_period_navigation_crosses_year_ends", () => {
  expect(shiftPeriod({ kind: "month", year: 2026, month: 12 }, 1)).toMatchObject({ year: 2027, month: 1 });
  expect(shiftPeriod({ kind: "month", year: 2026, month: 1 }, -1)).toMatchObject({ year: 2025, month: 12 });
  expect(shiftPeriod(y2026, -1)).toMatchObject({ year: 2025 });
  expect(isCurrentOrLater(nov, "2026-11-28")).toBe(true);
  expect(isCurrentOrLater({ ...nov, month: 10 }, "2026-11-28")).toBe(false);
});

test("test_compare_labels_name_the_compared_period", () => {
  expect(compareOptions(nov).map((o) => o.label)).toEqual(["vs last month", "vs Nov 2025"]);
  expect(compareOptions(y2026).map((o) => o.label)).toEqual(["vs last year"]);
  expect(compareName(nov, "prev")).toBe("October");
  expect(compareName({ kind: "month", year: 2026, month: 1 }, "prev")).toBe("December 2025");
  expect(compareName(nov, "last_year")).toBe("November 2025");
  expect(compareName(y2026, "prev")).toBe("2025");
});

test("test_money_is_formatted_from_integer_cents", () => {
  expect(formatMoney(184230)).toBe("1,842.30");
  expect(formatMoney(5)).toBe("0.05");
  expect(formatMoney(-7400)).toBe("−74.00");
  expect(formatMoney(123456789)).toBe("1,234,567.89");
  expect(compactMoney(1894000)).toBe("18.9k");
  expect(compactMoney(1899999)).toBe("18.9k"); // truncated, never rounded up
  expect(compactMoney(95000)).toBe("950");
});

test("test_display_ratios", () => {
  expect(percentOf(48640, 184230)).toBe("26%");
  expect(percentOf(1, 0)).toBe("");
  expect(changePercent(14000, 0)).toBe("new");
  expect(changePercent(-7400, 24660)).toBe("−30%");
  expect(changePercent(4620, 10267)).toBe("+45%");
  expect(barWidth(50, 100)).toBe("50%");
  expect(barWidth(0, 100)).toBe("0%");
  expect(barWidth(1, 100000)).toBe("1%"); // a tiny value still shows
});

test("test_hero_subtitle_month_and_year", () => {
  expect(heroSubtitle(nov, "2026-11-28", { name: "October", diff: 13720 }, null)).toBe("spent in November · 137.20 more than October");
  expect(heroSubtitle(nov, "2026-11-28", { name: "November 2025", diff: -500 }, null)).toBe("spent in November · 5.00 less than November 2025");
  expect(heroSubtitle(y2026, "2026-11-28", null, 187800)).toBe("spent so far in 2026 · about 1,878.00 a month");
  expect(paceText(nov, "2026-11-28")).toBe("Day 28 of 30 at this month's pace");
});

test("test_month_columns", () => {
  expect(monthColumns(nov).map((c) => c.label)).toEqual(["Jun", "Jul", "Aug", "Sep", "Oct", "Nov"]);
  expect(monthColumns(y2026).map((c) => c.label).join("")).toBe("JFMAMJJASOND");
  expect(monthSpan({ kind: "month", year: 2026, month: 3 })).toEqual({ from: "2025-10-01", to: "2026-03-31" });
});

test("test_trip_meta", () => {
  expect(tripMeta("2026-07-01", "2026-07-05", 5)).toBe("July · 5 days");
  expect(tripMeta("2026-06-28", "2026-07-02", 5)).toBe("Jun–Jul · 5 days");
  expect(tripMeta("2026-07-01", "2026-07-01", 1)).toBe("July · 1 day");
});

test("test_prefs_survive_throwing_storage", () => {
  const spy = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("denied");
  });
  const set = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("denied");
  });
  expect(readPref("k", ["a", "b"] as const, "a")).toBe("a");
  expect(() => writePref("k", "b")).not.toThrow();
  spy.mockRestore();
  set.mockRestore();
  writePref("k", "b");
  expect(readPref("k", ["a", "b"] as const, "a")).toBe("b");
  writePref("k", "zzz");
  expect(readPref("k", ["a", "b"] as const, "a")).toBe("a");
});

test("test_frequency_text", () => {
  expect(frequencyText("monthly")).toBe("monthly");
  expect(frequencyText("yearly")).toBe("yearly");
  expect(visitsText(1)).toBe("1 visit");
  expect(visitsText(2)).toBe("2 visits");
});

test("test_subscription_link_targets_rule_anchor", () => {
  expect(subscriptionLink({ group_id: 9, rule_id: 41 })).toBe("/g/9/recurring#rule-41");
});

test("test_shop_link_carries_merchant_and_period", () => {
  const link = shopLink(7, { merchant: "bar mario", label: "Bar & Mario" }, { from: "2026-11-01", to: "2026-11-30" });
  expect(link).toBe("/g/7/expenses?merchant=bar+mario&shop=Bar+%26+Mario&from=2026-11-01&to=2026-11-30");
  expect(new URLSearchParams(link.split("?")[1]).get("merchant")).toBe("bar mario");
});

// ---- 051 ----
import { chooseScope, daySpanText, defaultGroupPeriod, insightScopes, spansThirteenMonths } from "./insights";

const profile = (main: number | null) => ({ authenticated: true, profile: { id: 7, main_group_id: main } });

test("test_guest_has_only_the_group_scope_and_no_main_group_card", () => {
  expect(insightScopes({ authenticated: false, profile: null }, { is_main: false, link_active: null })).toEqual({ options: ["group"], needsMain: false });
});

test("test_profile_without_main_group_is_asked_to_choose_one", () => {
  expect(insightScopes(profile(null), { is_main: false, link_active: null })).toEqual({ options: ["group"], needsMain: true });
});

test("test_home_scope_only_in_the_main_group_or_an_actively_linked_group", () => {
  expect(insightScopes(profile(1), { is_main: true, link_active: null }).options).toEqual(["group", "home"]);
  expect(insightScopes(profile(1), { is_main: false, link_active: true }).options).toEqual(["group", "home"]);
  expect(insightScopes(profile(1), { is_main: false, link_active: false }).options).toEqual(["group"]);
  expect(insightScopes(profile(1), { is_main: false, link_active: null }).options).toEqual(["group"]);
});

test("test_remembered_home_scope_falls_back_to_group_where_home_is_not_offered", () => {
  expect(chooseScope("home", ["group", "home"])).toBe("home");
  expect(chooseScope("home", ["group"])).toBe("group");
  expect(chooseScope(null, ["group", "home"])).toBe("group");
  expect(chooseScope("garbage", ["group", "home"])).toBe("group");
});

test("test_a_past_trip_opens_on_the_month_of_its_last_expense", () => {
  expect(defaultGroupPeriod("month", "2026-12-05", "2026-07-07")).toEqual({ kind: "month", year: 2026, month: 7 });
  expect(defaultGroupPeriod("month", "2026-12-05", "2026-12-01")).toEqual({ kind: "month", year: 2026, month: 12 });
  expect(defaultGroupPeriod("month", "2026-12-05", null)).toEqual({ kind: "month", year: 2026, month: 12 });
  expect(defaultGroupPeriod("year", "2026-12-05", "2025-08-01")).toEqual({ kind: "year", year: 2025, month: 8 });
});

test("test_year_over_year_needs_thirteen_calendar_months", () => {
  expect(spansThirteenMonths("2025-01-31", "2026-01-01")).toBe(true);
  expect(spansThirteenMonths("2025-01-01", "2025-12-31")).toBe(false);
  expect(spansThirteenMonths(null, "2026-01-01")).toBe(false);
});

test("test_day_span_text_counts_days_and_names_the_range", () => {
  expect(daySpanText("2026-07-03", "2026-07-07", 5)).toBe("5 days · 3 Jul – 7 Jul");
  expect(daySpanText("2026-07-03", "2026-07-03", 1)).toBe("1 day · 3 Jul");
});
