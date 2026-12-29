// Ticket 081: answers for tests; the figures are the plan's worked example (10 to 19 December 2026).
import type { AdvanceRow, Trip, TripDay, TripView } from "./trip";

/** The 14th, the middle of the trip: 30.00 left for today. */
export const day = (over: Partial<TripDay> = {}): TripDay => ({
  date: "2026-12-14",
  phase: "running",
  days_to_go: null,
  days_left: 6,
  total_cents: 73000,
  before_cents: 21200,
  today_cents: 1800,
  later_cents: 0,
  average_cents: 5300,
  state: "ok",
  can_spend_cents: 3000,
  over_cents: null,
  coming_days_cents: 5400,
  plan_diff_cents: -1200,
  budget_left_cents: 27000,
  local: null,
  ...over,
});

/** The next morning, as if nothing more was recorded. */
export const tomorrow = (over: Partial<TripDay> = {}): TripDay =>
  day({ date: "2026-12-15", days_left: 5, before_cents: 23000, today_cents: 0, average_cents: 4600, can_spend_cents: 5400, coming_days_cents: 6750, plan_diff_cents: 2000, ...over });

export const noBudget = { state: null, can_spend_cents: null, over_cents: null, coming_days_cents: null, plan_diff_cents: null, budget_left_cents: null } as const;

export const advanceRow = (over: Partial<AdvanceRow> = {}): AdvanceRow => ({ expense_id: 9, description: "Flight", date: "2026-11-20", cents: 30000, reason: "before_start", ...over });

export const view = (over: Partial<TripView> = {}): TripView => ({
  person_id: null,
  person_name: null,
  mine: false,
  budget: { id: 5, amount_cents: 100000, visible_to_others: false },
  advance: { cents: 50000, count: 2, rows: [advanceRow(), advanceRow({ expense_id: 10, description: "Hotel", date: "2026-12-10", cents: 20000, reason: "category" })] },
  days: [day(), tomorrow()],
  ...over,
});

export const mine = (over: Partial<TripView> = {}): TripView =>
  view({ person_id: 1, person_name: "Ann", mine: true, budget: null, days: [day({ ...noBudget, total_cents: 36500, average_cents: 2650 })], ...over });

export const trip = (over: Partial<Trip> = {}): Trip => ({ currency: "EUR", start_date: "2026-12-10", end_date: "2026-12-19", finished_from: "2026-12-20", views: [view(), mine()], ...over });

export const nothingSet = (): Trip => ({ currency: "EUR", start_date: null, end_date: null, finished_from: null, views: [] });
