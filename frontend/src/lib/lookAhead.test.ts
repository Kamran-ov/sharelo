import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

import { basisText, expectedText, hasLookAhead, leftOutText, unansweredLines, whenText } from "./lookAhead";
import { lookAhead, planned, tooLittleData } from "./lookAhead.fixture";

test("test_the_expected_end_is_a_range_one_number_or_at_least", () => {
  expect(expectedText(lookAhead())).toBe("1,815.66 – 1,841.86");
  expect(expectedText(lookAhead({ expected: { cents: 182876, low_cents: 182876, high_cents: 182876 } }))).toBe("1,828.76");
  expect(expectedText(tooLittleData())).toBe("at least 1,397.99");
});

test("test_the_basis_names_its_months_and_the_years_only_when_they_differ", () => {
  expect(basisText(["2026-10", "2026-11", "2026-12"])).toBe("Estimated from October to December");
  expect(basisText(["2026-10", "2026-11"])).toBe("Estimated from October and November");
  expect(basisText(["2026-11", "2026-12", "2027-01"])).toBe("Estimated from November 2026 to January 2027");
});

test("test_left_out_purchases_are_named_with_amount_and_date", () => {
  expect(leftOutText(lookAhead().estimate!.left_out)).toBe("Without one-off purchases: Sofa 900.00 (14 Nov)");
  expect(leftOutText([])).toBeNull();
});

test("test_a_known_payment_says_when_and_why_it_is_not_recorded", () => {
  const today = "2026-12-15";
  expect(whenText(planned(), today)).toBe("20 December");
  expect(whenText(planned({ date: today }), today)).toBe("today");
  expect(whenText(planned({ date: "2026-12-01", state: "late" }), today)).toBe("expected 1 December, not recorded yet");
  expect(whenText(planned({ date: "2026-12-02", state: "in_review" }), today)).toBe("2 December · waiting in your bank review");
  expect(whenText(planned({ date: "2027-01-01" }), today)).toBe("1 January 2027");
});

test("test_unanswered_payments_get_one_line_per_group", () => {
  const row = (label: string, group_id: number) => ({ label, group_id, group_name: "x" });
  expect(unansweredLines([row("Landlord", 7), row("Gym", 7), row("Wifi", 5)])).toEqual([
    { groupId: 7, text: "2 payments look recurring but are not tracked, so not counted here: Landlord, Gym" },
    { groupId: 5, text: "1 payment looks recurring but is not tracked, so not counted here: Wifi" },
  ]);
  expect(unansweredLines([])).toEqual([]);
});

test("test_only_a_trip_with_nothing_to_say_has_no_card", () => {
  const nothing = tooLittleData({ known: { total_cents: 0, rows: [] } });
  expect(hasLookAhead(nothing, { kind: "trip" })).toBe(false);
  expect(hasLookAhead(nothing, { kind: "home" })).toBe(true);
  expect(hasLookAhead(nothing, null)).toBe(true);
  expect(hasLookAhead(tooLittleData(), { kind: "trip" })).toBe(true);
});

test("test_the_old_forecast_is_nowhere_on_the_screens", () => {
  const src = path.resolve(__dirname, "..");
  const files = (readdirSync(src, { recursive: true }) as string[]).filter((f) => /\.tsx?$/.test(f) && !/\.test\.|\/api\//.test(f));
  expect(files.length).toBeGreaterThan(100);
  expect(files.filter((f) => /\bon track\b|projection_cents/i.test(readFileSync(path.join(src, f), "utf8")))).toEqual([]);
});
