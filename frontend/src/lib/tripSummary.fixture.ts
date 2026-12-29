// Ticket 082: the plan's worked example as the API answers it. Ann (1) looks at the trip.
import type { CompareRow, TripCompare, TripSummary } from "./tripSummary";

const expense = (n: number, label: string, cents: number, date: string, category: string) => ({ key: `expense:${n}`, label, cents, date, category });

export const summary = (over: Partial<TripSummary> = {}): TripSummary => ({
  currency: "EUR",
  start_date: "2026-12-10",
  end_date: "2026-12-19",
  finished_from: "2026-12-20",
  first: "2026-12-10",
  last: "2026-12-19",
  days: 10,
  from: "2026-11-20",
  to: "2026-12-19",
  expense_count: 12,
  total_cents: 101100,
  per_day_cents: 10110,
  people_count: 3,
  per_person_day_cents: 3370,
  advance_cents: 50000,
  on_spot_cents: 51100,
  on_spot_per_day_cents: 5110,
  categories: [
    { key: "1", label: "Transportation", cents: 50000 },
    { key: "2", label: "Food and drink", cents: 45100 },
    { key: "3", label: "Bea's classes", cents: 6000 },
  ],
  people: [
    { person: 1, label: "Ann", color_slot: 1, spent_cents: 48884, paid_cents: 101100, per_day_cents: 4888, expense_count: 12 },
    { person: 2, label: "Bea Rossi", color_slot: 2, spent_cents: 48883, paid_cents: 0, per_day_cents: 4888, expense_count: 12 },
    { person: 3, label: "Carl", color_slot: 3, spent_cents: 3333, paid_cents: 0, per_day_cents: 333, expense_count: 1 },
    { person: 4, label: "Dan", color_slot: 4, spent_cents: 0, paid_cents: 0, per_day_cents: 0, expense_count: 0 },
  ],
  top_day: { date: "2026-12-10", cents: 24000, advance_cents: 20000 },
  top_expenses: [
    expense(1, "Flight", 30000, "2026-11-20", "Plane"),
    expense(2, "Hotel", 20000, "2026-12-10", "Hotel"),
    expense(3, "Dinner with Carla", 10000, "2026-12-17", "Dining out"),
    expense(4, "Gift 50.00 for BEA", 7200, "2026-12-13", "Gifts"),
    expense(5, "", 6500, "2026-12-11", "Bea's classes"),
  ],
  budgets: [
    { person_id: null, person_name: null, mine: false, amount_cents: 100000, spent_cents: 101100, left_cents: -1100 },
    { person_id: 1, person_name: "Ann", mine: true, amount_cents: 54321, spent_cents: 48884, left_cents: 5437 },
  ],
  settled: false,
  ...over,
});

export const compared = (over: Partial<CompareRow> = {}): CompareRow => ({
  group_id: 1,
  name: "Rome",
  currency: "EUR",
  finished_from: "2026-12-20",
  first: "2026-12-10",
  last: "2026-12-19",
  days: 10,
  people_count: 3,
  total_cents: 101100,
  per_person_day_cents: 3370,
  converted: { total_cents: 101100, per_person_day_cents: 3370 },
  ...over,
});

export const compare = (over: Partial<TripCompare> = {}): TripCompare => ({
  currency: "EUR",
  trips: [
    compared(),
    compared({ group_id: 2, name: "Tokyo", currency: "JPY", finished_from: "2026-05-05", first: "2026-05-01", last: "2026-05-04", days: 4, people_count: 1, total_cents: 460000, per_person_day_cents: 115000, converted: { total_cents: 2500, per_person_day_cents: 625 } }),
    compared({ group_id: 3, name: "Baku", currency: "AZN", finished_from: "2025-05-03", first: "2025-05-01", last: "2025-05-02", days: 2, people_count: 2, total_cents: 90000, per_person_day_cents: 22500, converted: null }),
    compared({ group_id: 4, name: "Bali", finished_from: "2027-01-05" }),
    compared({ group_id: 5, name: "Next summer", finished_from: null, last: null }),
  ],
  ...over,
});
