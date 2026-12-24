// Test data of ticket 065: one year as the API answers it.
import type { YearReview } from "./yearReview";

const row = (key: string, label: string, cents: number, over: object = {}) => ({ key, label, cents, ...over });
const MONTHS = Array.from({ length: 12 }, (_, i) => ({ key: `2025-${String(i + 1).padStart(2, "0")}`, cents: (i + 1) * 10000 }));

export const REPORT: YearReview = {
  currency: "EUR",
  years: [2023, 2024, 2025],
  year: 2025,
  from: "2025-01-01",
  to: "2025-12-31",
  running: false,
  until: "2025-12-31",
  total_cents: 780000,
  per_month_cents: 65000,
  compare: { from: "2024-01-01", to: "2024-12-31", total_cents: 840000, diff_cents: -60000 },
  no_compare: null,
  months: MONTHS,
  highest: MONTHS[11],
  lowest: MONTHS[0],
  categories: [row("1", "Home", 390000), row("2", "Food and drink", 262500), row("3", "Life", 127500)],
  grew: [row("3", "Life", 127500, { compare_cents: 0, diff_cents: 127500 }), row("1", "Home", 390000, { compare_cents: 360000, diff_cents: 30000 })],
  shrank: [row("4", "Utilities", 0, { compare_cents: 98765, diff_cents: -98765 }), row("2", "Food and drink", 262500, { compare_cents: 350000, diff_cents: -87500 })],
  people: [
    { person: 1, label: "Ann", color_slot: 1, spent_cents: 312000, shared_cents: 300000, personal_cents: 12000, paid_cents: 1 },
    { person: 2, label: "Bea", color_slot: 2, spent_cents: 468000, shared_cents: 300000, personal_cents: 168000, paid_cents: 1 },
  ],
  trips: [
    row("trip:5", "Rome, €400 budget", 40000, { first: "2025-07-01", last: "2025-07-04", days: 4, per_day_cents: 10000 }),
    row("trip:6", "Oslo", 61240, { first: "2025-12-05", last: "2025-12-05", days: 1, per_day_cents: 61240 }),
  ],
  trips_total_cents: 101240,
  top_trip: "trip:6",
  shops_by_money: [row("merchant:esselunga", "Esselunga", 216078, { count: 12 }), row("merchant:bar luce", "Bar Luce", 10800, { count: 24 })],
  shops_by_visits: [row("merchant:bar luce", "Bar Luce", 10800, { count: 24 }), row("merchant:esselunga", "Esselunga", 216078, { count: 12 })],
  fixed_cents: 358800,
  flexible_cents: 421200,
  subscriptions: null,
  top_expenses: [row("expense:1", "Gift 50.00", 125000, { date: "2025-03-22", category: "Furniture" }), row("expense:2", "", 64000, { date: "2025-10-02", category: "Bus/train" })],
};
