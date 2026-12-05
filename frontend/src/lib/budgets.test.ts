import { budgetLine, percentText, stateWords, type BudgetStatusRow } from "./budgets";

const row = (over: Partial<BudgetStatusRow>): BudgetStatusRow => ({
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

test("test_projected_over_shows_on_track_to", () => {
  expect(budgetLine(row({ projected_cents: 51240, projected_over: true })).projectedText).toBe("on track to 512.40");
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
