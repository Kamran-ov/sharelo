import { budgetBody, budgetLine, budgetListLink, budgetNotes, budgetSections, budgetView, byPeriod, carriedText, EMPTY_DRAFT, paceText, percentText, stateWords, suggestionText, type BudgetStatusRow } from "./budgets";
import { EVERYONE, type Lens } from "./people";

const row = (over: Partial<BudgetStatusRow>): BudgetStatusRow => ({
  period: "monthly",
  period_from: "2026-12-01",
  period_to: "2026-12-31",
  person_id: null,
  person_name: null,
  mine: false,
  visible_to_others: false,
  carry_over: false,
  carried_cents: null,
  available_cents: over.limit_cents ?? 40000,
  year_passed_tenths: null,
  expected_cents: null,
  ahead_cents: null,
  budget_id: 1,
  category_id: 20,
  category_label: "Food and drink › Groceries",
  level: 2,
  limit_cents: 40000,
  spent_cents: 31280,
  remaining_cents: 8720,
  over_by_cents: 0,
  percent_tenths: 782,
  state: "ok",
  projected_cents: null,
  projected_over: false,
  projected_estimated: true,
  ...over,
});

test("test_ok_row_text_has_no_state_words", () => {
  const line = budgetLine(row({}));
  expect(line.spentText).toBe("312.80 / 400.00");
  expect(line.percentText).toBe("78.2%");
  expect(line.stateWords).toBeNull();
  expect(line.ariaLabel).toBe("Food and drink › Groceries: 312.80 of 400.00, 78.2%");
});

test("test_warning_row_says_almost_used", () => {
  const line = budgetLine(row({ spent_cents: 32280, percent_tenths: 807, state: "warning" }));
  expect(line.stateWords).toBe("almost used");
  expect(line.percentText).toBe("80.7%");
  expect(line.ariaLabel).toContain("almost used");
});

test("test_over_by_uses_the_api_figure_not_a_subtraction", () => {
  // over_by_cents deliberately differs from spent − limit: the text must show the API field.
  const line = budgetLine(row({ spent_cents: 42310, percent_tenths: 1057, state: "over", over_by_cents: 2310 }));
  expect(line.stateWords).toBe("over by 23.10");
  expect(stateWords({ state: "over", over_by_cents: 1 })).toBe("over by 0.01");
});

test("test_an_expected_end_over_the_budget_is_said", () => {
  expect(budgetLine(row({ projected_cents: 51240, projected_over: true })).projectedText).toBe("expected 512.40");
  expect(budgetLine(row({ projected_cents: 51240, projected_over: true, projected_estimated: false })).projectedText).toBe("at least 512.40");
  expect(budgetLine(row({ projected_cents: 30000, projected_over: false })).projectedText).toBeNull();
});

test("test_bar_width_is_capped_at_100", () => {
  expect(budgetLine(row({ percent_tenths: 1500, state: "over" })).barWidth).toBe(100);
  expect(budgetLine(row({ percent_tenths: 782 })).barWidth).toBeCloseTo(78.2);
});

test("test_percent_text_from_tenths", () => {
  expect(percentText(800)).toBe("80%");
  expect(percentText(1000)).toBe("100%");
  expect(percentText(5)).toBe("0.5%");
});

test("test_budget_percent_text_at_the_warning_edges", () => {
  // 044 class 13: integer tenths, never rounded up across the 80 % / 100 % thresholds.
  const cases: [number, string][] = [
    [0, "0%"],
    [799, "79.9%"],
    [800, "80%"],
    [999, "99.9%"],
    [1000, "100%"],
    [12345, "1234.5%"],
  ];
  for (const [tenths, text] of cases) expect(percentText(tenths), String(tenths)).toBe(text);
});

// ---- 071 ----

const ANN = { id: 71, label: "Ann", slot: 1 };
const BEA = { id: 72, label: "Bea", slot: 2 };
const of = (person: typeof ANN): Lens => ({ person, measure: "spent" });

test("test_carried_amount_and_limit_stand_apart_on_their_own_line", () => {
  const carried = row({ carry_over: true, carried_cents: -6235, available_cents: 33765, spent_cents: 27012, percent_tenths: 800, state: "warning" });
  const line = budgetLine(carried);
  expect(line.spentText).toBe("270.12 / 337.65");
  expect(line.carriedText).toBe("Limit 400.00 · −62.35 carried from November");
  expect(line.ariaLabel).toContain("Limit 400.00 · −62.35 carried from November");
  expect(carriedText(row({ carried_cents: 5000, period_from: "2027-01-01" }))).toBe("Limit 400.00 · +50.00 carried from December");
  expect(carriedText(row({ carried_cents: 0 }))).toBeNull();
  expect(carriedText(row({}))).toBeNull();
});

test("test_nothing_left_fills_the_bar_and_says_so", () => {
  const zero = budgetLine(row({ available_cents: 0, spent_cents: 0, percent_tenths: null, state: "warning" }));
  expect([zero.percentText, zero.stateWords, zero.barWidth]).toEqual(["nothing left", null, 100]);
  const below = budgetLine(row({ available_cents: -5000, spent_cents: 0, percent_tenths: null, state: "over", over_by_cents: 5000 }));
  expect([below.spentText, below.stateWords, below.barWidth]).toEqual(["0.00 / −50.00", "over by 50.00", 100]);
});

test("test_pace_words", () => {
  const pace = (ahead: number) => paceText({ year_passed_tenths: 501, ahead_cents: ahead });
  expect(pace(17000)).toBe("50% of the year has passed · 170.00 ahead");
  expect(pace(-17000)).toBe("50% of the year has passed · 170.00 behind");
  expect(pace(0)).toBe("50% of the year has passed · on pace");
  expect(paceText({ year_passed_tenths: null, ahead_cents: null })).toBeNull();
});

test("test_which_budgets_each_view_shows", () => {
  const whole = row({ budget_id: 1 });
  const mine = row({ budget_id: 2, person_id: 71, mine: true, state: "warning" });
  const beas = row({ budget_id: 3, person_id: 72, person_name: "Bea" });
  const rows = [whole, mine, beas];
  const view = (lens: Lens, solo = false, list = rows) => budgetView(list, { lens, me: 71, solo });
  expect(view(EVERYONE)).toEqual({ kind: "rows", title: "Budgets", rows: [whole], own: { id: 71, text: "Your own budgets: 1, 1 almost used" } });
  expect(view(of(ANN))).toEqual({ kind: "rows", title: "Ann’s budgets", rows: [mine], own: null });
  expect(view(of(BEA))).toEqual({ kind: "rows", title: "Bea’s budgets", rows: [beas], own: null });
  expect(view({ person: BEA, measure: "paid" })).toEqual({ kind: "paid" });
  expect(view({ person: null, measure: "paid" }, false, [])).toEqual({ kind: "nothing" });
  // A Home with one person has no filter, so nothing may be out of reach.
  expect(view(EVERYONE, true, [whole, mine])).toEqual({ kind: "rows", title: "Budgets", rows: [whole, mine], own: null });
  expect(view(EVERYONE, false, [])).toEqual({ kind: "nothing" });
  expect(view(EVERYONE, false, [beas])).toEqual({ kind: "nothing" });
});

test("test_a_partner_without_visible_budgets_reads_the_same_as_one_without_any", () => {
  expect(budgetView([row({})], { lens: of(BEA), me: 71, solo: false })).toEqual({ kind: "none", mine: false, text: "No budgets to show for Bea." });
  expect(budgetView([row({})], { lens: of(ANN), me: 71, solo: false })).toEqual({ kind: "none", mine: true, text: "You have no budgets of your own." });
});

test("test_yearly_rows_stand_under_their_year", () => {
  const year = row({ budget_id: 2, period: "yearly", period_from: "2026-01-01", period_to: "2026-12-31" });
  expect(byPeriod([year, row({})], "2026-12-20")).toEqual({ monthly: [row({})], yearly: [year], yearTitle: "This year" });
  expect(byPeriod([year], "2027-01-02").yearTitle).toBe("2026");
});

test("test_the_list_behind_a_row_has_its_own_period_and_person", () => {
  expect(budgetListLink(row({}), 7)).toBe("/g/7/expenses?from=2026-12-01&to=2026-12-31&category=20&home=1");
  const year = row({ period: "yearly", period_from: "2026-01-01", period_to: "2026-12-31", person_id: 72 });
  const url = new URL(budgetListLink(year, 7), "https://x");
  expect(Object.fromEntries(url.searchParams)).toMatchObject({ from: "2026-01-01", to: "2026-12-31", category: "20", home: "1", share_of: "72" });
});

test("test_the_form_sends_only_what_differs_from_a_monthly_group_budget", () => {
  const draft = { ...EMPTY_DRAFT, category: "21", amount: "400" };
  expect(budgetBody(draft)).toEqual({ category: 21, amount_cents: 40000 });
  expect(budgetBody({ ...draft, who: "me", carryOver: true, visible: true })).toEqual({ category: 21, amount_cents: 40000, person: "me", carry_over: true, visible_to_others: true });
  // A switch whose control is gone again is not sent.
  expect(budgetBody({ ...draft, period: "yearly", carryOver: true, visible: true })).toEqual({ category: 21, amount_cents: 40000, period: "yearly" });
  expect(budgetBody({ ...draft, amount: "4o0" })).toBeNull();
});

test("test_suggestion_names_its_months", () => {
  const months = ["07", "08", "09", "10", "11"].map((m, i) => ({ month: `2026-${m}`, cents: i * 1000 }));
  const s = { currency: "EUR", months, average_cents: 2000, suggested_cents: 2000 };
  expect(suggestionText(s, "monthly")).toEqual({ headline: "Average of Jul–Nov 2026: 20.00 a month", months: "Jul 0.00 · Aug 10.00 · Sep 20.00 · Oct 30.00 · Nov 40.00", note: null, cents: 2000 });
  const yearly = suggestionText({ ...s, suggested_cents: 24000 }, "yearly");
  expect([yearly.headline, yearly.cents]).toEqual(["Average of Jul–Nov 2026: 20.00 a month × 12 months", 24000]);
  expect(yearly.note).toMatch(/yearly bills/);
  const turn = [{ month: "2026-12", cents: 1 }, { month: "2027-01", cents: 1 }];
  expect(suggestionText({ ...s, months: turn }, "monthly").headline).toMatch(/^Average of Dec 2026–Jan 2027:/);
  expect(suggestionText({ ...s, months: [], average_cents: null, suggested_cents: null }, "monthly")).toEqual({ headline: "Not enough full months yet.", months: null, note: null, cents: null });
  expect(suggestionText({ ...s, average_cents: null, suggested_cents: null }, "monthly").headline).toBe("Nothing spent here in Jul–Nov 2026.");
});

test("test_settings_sections_and_notes", () => {
  const b = (over: object) => ({ id: 1, category: 21, category_label: "Groceries", level: 2, amount_cents: 1, period: "monthly" as const, person_id: null, person_name: null, mine: false, visible_to_others: false, carry_over: false, ...over });
  const mine = b({ id: 2, person_id: 71, person_name: "Ann", mine: true, visible_to_others: true, carry_over: true });
  const shared = b({ id: 3, person_id: 72, person_name: "Bea", visible_to_others: true });
  expect(budgetSections([b({})])).toEqual([{ key: "group", title: null, rows: [b({})] }]);
  expect(budgetSections([shared, mine, b({})]).map((p) => [p.title, p.rows.map((r) => r.id)])).toEqual([["Whole group", [1]], ["Yours", [2]], ["Shared with you", [3]]]);
  expect([budgetNotes(b({})), budgetNotes(mine), budgetNotes(shared)]).toEqual(["", "carries over · others can see it", "Bea"]);
});
