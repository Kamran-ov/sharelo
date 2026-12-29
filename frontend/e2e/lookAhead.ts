// Shared by the phone and desktop specs of ticket 080. Seed: `e2e_reset --with-look-ahead`
// (backend/ledger/management/look_ahead_seed.py), dates relative to today.
import path from "node:path";

import { expect, type Page } from "@playwright/test";

import { apiCall, HOME, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

export type Layout = "phone" | "desktop";
type Look = {
  spent_cents: number;
  known: { total_cents: number; rows: { label: string; cents: number; state: string }[] };
  estimate: { cents: number };
  expected: { cents: number; low_cents: number; high_cents: number };
  usual_month_cents: number;
};

/** As the app writes money: 1234567 → "12,345.67". */
const money = (cents: number) => `${Math.trunc(cents / 100).toLocaleString("en-US")}.${String(cents % 100).padStart(2, "0")}`;
const look = (page: Page) => apiCall(page, "GET", "/home/analytics/look-ahead/") as Promise<Look>;

async function openInsights(page: Page) {
  await page.goto(`/g/${HOME}/insights?scope=home`);
  await expect(page.getByTestId("look-ahead")).toBeVisible();
}

async function checkFigures(page: Page): Promise<Look> {
  const d = await look(page);
  expect(d.spent_cents + d.known.total_cents + d.estimate.cents).toBe(d.expected.cents);
  const card = page.getByTestId("look-ahead");
  await expect(card.getByTestId("part-spent")).toHaveText(money(d.spent_cents));
  await expect(card.getByTestId("part-known")).toHaveText(money(d.known.total_cents));
  await expect(card.getByTestId("part-everyday")).toHaveText(money(d.estimate.cents));
  const { cents, low_cents, high_cents } = d.expected;
  await expect(card.getByTestId("expected-end")).toHaveText(low_cents === high_cents ? money(cents) : `${money(low_cents)} – ${money(high_cents)}`);
  await expect(card.getByTestId("usual-month")).toHaveText(`Usual month: ${money(d.usual_month_cents)}`);
  return d;
}

/** The card equals the API to the cent; a new expense moves it by exactly its amount. */
export async function checkCard(page: Page) {
  await openInsights(page);
  const before = await checkFigures(page);
  const card = page.getByTestId("look-ahead");
  await expect(card.getByTestId("planned-row").filter({ hasText: "Netflix" })).toContainText("today");
  const spotify = card.getByTestId("planned-row").filter({ hasText: "Spotify" });
  await expect(spotify).toContainText("waiting in your bank review");
  await expect(spotify).toContainText("14.99"); // the row's amount, not the 12.99 recorded last
  await expect(card.getByTestId("left-out")).toContainText("Sofa 900.00");
  // Plan review: the only sign that the end is low by a payment nobody has answered yet.
  await expect(card.getByTestId("unanswered")).toContainText("1 payment looks recurring but is not tracked, so not counted here: Landlord");

  await seedExpense(page, { amount_cents: 2500, description: "Ice cream" });
  await openInsights(page);
  const after = await checkFigures(page);
  expect(after.expected.cents).toBe(before.expected.cents + 2500);
}

/** Recording a known payment moves it from Known to Spent; the end stays where it was. */
export async function checkKnownBecomesSpent(page: Page) {
  await openInsights(page);
  const before = await look(page);
  await seedExpense(page, { amount_cents: 1799, description: "Netflix" });
  await openInsights(page);
  const after = await checkFigures(page);
  expect(after.known.rows.map((r) => r.label)).not.toContain("Netflix");
  expect(after.expected.cents).toBe(before.expected.cents);
}

export async function checkNextThirtyDays(page: Page) {
  await page.goto(`/g/${HOME}/recurring`);
  const card = page.getByTestId("next-payments");
  await expect(card.getByTestId("planned-row").filter({ hasText: "Internet" })).toContainText("30.00");
  const api = (await apiCall(page, "GET", `/groups/${HOME}/recurring/upcoming/`)) as { total_cents: number; rows: unknown[] };
  await expect(card.getByTestId("next-payments-total")).toHaveText(money(api.total_cents));
  expect(api.rows.length).toBeGreaterThanOrEqual(3);
  await card.getByRole("link", { name: /Internet/ }).click();
  await expect(page).toHaveURL(/#rule-\d+$/);
}

/** 5,000 expenses over Home and 8 linked trips; printed for the REPORT. */
export async function checkSpeed(page: Page) {
  resetFixture("--many-expenses", "5000", "--tracked-payments", "10");
  await loginAsFixtureUser(page);
  for (const [name, url] of [
    ["Home", "/home/analytics/look-ahead/"],
    ["group", `/groups/${HOME}/analytics/look-ahead/`],
    ["next 30 days", `/groups/${HOME}/recurring/upcoming/`],
    ["budgets", `/groups/${HOME}/budgets/status/`],
  ]) {
    for (const n of [1, 2, 3]) {
      const start = Date.now();
      await apiCall(page, "GET", url);
      const took = Date.now() - start;
      console.log(`080 speed: run ${n} ${name} ${took} ms`);
      expect(took, name).toBeLessThan(1000);
    }
  }
}

// ---- screenshots: 15 December 2026 with the plan's worked example. The server's clock cannot be
// moved, so the browser's is and the answers are stubbed. ----

const row = (over: object) => ({ key: "tracked:4:2026-12-20", label: "Netflix", date: "2026-12-20", cents: 1799, rule_id: null, tracked_id: 4, group_id: HOME, group_name: "Home", state: "due", ...over });
const MIDDLE = {
  currency: "EUR",
  today: "2026-12-15",
  from: "2026-12-01",
  to: "2026-12-31",
  spent_cents: 138000,
  dated_later_cents: 0,
  known: { total_cents: 1799, rows: [row({})] },
  known_end_cents: 139799,
  estimate: { cents: 43077, months: ["2026-09", "2026-10", "2026-11"], days_left: 16, left_out: [{ expense_id: 9, label: "Sofa", date: "2026-11-14", cents: 90000 }] },
  expected: { cents: 182876, low_cents: 181566, high_cents: 184186 },
  usual_month_cents: 87799,
  unanswered: [{ label: "Landlord", group_id: HOME, group_name: "Home" }],
};
const TOO_LITTLE = { ...MIDDLE, estimate: null, expected: null, usual_month_cents: null, unanswered: [] };
const REPORT = {
  currency: "EUR",
  from: "2026-12-01",
  to: "2026-12-31",
  total_cents: 138000,
  per_month_cents: null,
  compare: { from: "2026-11-01", to: "2026-11-30", total_cents: 170799 },
  changes: [],
  rows: [
    { key: "10", label: "Home", cents: 100000, compare_cents: 0, diff_cents: 100000 },
    { key: "20", label: "Food and drink", cents: 38000, compare_cents: 76000, diff_cents: -38000 },
  ],
};
const BUDGET = {
  budget_id: 1, category_id: 20, category_label: "Food and drink", level: 1, period: "monthly", period_from: "2026-12-01", period_to: "2026-12-31",
  person_id: null, person_name: null, mine: false, visible_to_others: false, carry_over: false, carried_cents: null, limit_cents: 60000, available_cents: 60000,
  spent_cents: 38000, remaining_cents: 22000, over_by_cents: 0, percent_tenths: 633, state: "ok", projected_cents: 81276, projected_over: true, projected_estimated: true,
  year_passed_tenths: null, expected_cents: null, ahead_cents: null,
};
const STATES: [string, object, object[]][] = [
  ["middle-of-the-month", MIDDLE, []],
  ["too-little-data", TOO_LITTLE, []],
  ["over-budget", MIDDLE, [BUDGET]],
];

export async function lookAheadShots(page: Page, layout: Layout) {
  await page.clock.setFixedTime(new Date("2026-12-15T12:00:00"));
  let [, answer, budgets] = STATES[0];
  await page.route("**/api/home/analytics/**", (route) => {
    const url = route.request().url();
    if (url.includes("look-ahead")) return route.fulfill({ json: answer });
    return url.includes("by=") ? route.fulfill({ json: { ...REPORT, rows: [], total_cents: 0 } }) : route.fulfill({ json: REPORT });
  });
  await page.route("**/budgets/status/**", (route) => route.fulfill({ json: { currency: "EUR", month: "2026-12", year: 2026, rows: budgets } }));
  for (const state of STATES) {
    [, answer, budgets] = state;
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.goto(`/g/${HOME}/insights?scope=home`);
      await expect(page.getByTestId("expected-end")).toBeVisible();
      if (budgets.length > 0) await expect(page.getByText("expected 812.76")).toBeVisible();
      if (layout === "phone") {
        await page.addStyleTag({ content: "nav { position: static !important; }" });
      }
      await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/080/${layout}-${state[0]}-${scheme}.png`), fullPage: true });
    }
  }
}

export async function nextThirtyDaysShots(page: Page, layout: Layout) {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto(`/g/${HOME}/recurring`);
    await expect(page.getByTestId("next-payments")).toBeVisible();
    await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/080/${layout}-next-30-days-${scheme}.png`) });
  }
}
