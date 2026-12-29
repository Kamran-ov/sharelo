// Ticket 080: answers for tests; the figures are the plan's worked example (15 December 2026).
import type { LookAhead, PlannedPayment, Upcoming } from "./lookAhead";

export const planned = (over: Partial<PlannedPayment> = {}): PlannedPayment => ({
  key: "tracked:4:2026-12-20",
  label: "Netflix",
  date: "2026-12-20",
  cents: 1799,
  rule_id: null,
  tracked_id: 4,
  group_id: 7,
  group_name: "Home",
  state: "due",
  ...over,
});

export const lookAhead = (over: Partial<LookAhead> = {}): LookAhead => ({
  currency: "EUR",
  today: "2026-12-15",
  from: "2026-12-01",
  to: "2026-12-31",
  spent_cents: 138000,
  dated_later_cents: 0,
  known: { total_cents: 1799, rows: [planned()] },
  known_end_cents: 139799,
  estimate: {
    cents: 43077,
    months: ["2026-09", "2026-10", "2026-11"],
    days_left: 16,
    left_out: [{ expense_id: 9, label: "Sofa", date: "2026-11-14", cents: 90000 }],
  },
  expected: { cents: 182876, low_cents: 181566, high_cents: 184186 },
  usual_month_cents: 87799,
  unanswered: [],
  ...over,
});

export const tooLittleData = (over: Partial<LookAhead> = {}) => lookAhead({ estimate: null, expected: null, usual_month_cents: null, ...over });

export const upcoming = (over: Partial<Upcoming> = {}): Upcoming => ({
  currency: "EUR",
  today: "2026-12-15",
  to: "2027-01-13",
  total_cents: 101799,
  rows: [planned(), planned({ key: "rule:3:2027-01-01", label: "Rent", date: "2027-01-01", cents: 100000, rule_id: 3, tracked_id: null })],
  ...over,
});
