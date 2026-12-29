// Shared by the phone and desktop specs of ticket 081. Seed: `e2e_reset --with-trip`
// (backend/ledger/management/trip_seed.py), dates relative to today.
import path from "node:path";

import { expect, type Page } from "@playwright/test";

import { apiCall, categoryId, today } from "./helpers";

export type Layout = "phone" | "desktop";
type Day = { date: string; can_spend_cents: number | null; over_cents: number | null; total_cents: number; before_cents: number; today_cents: number };
type Trip = { start_date: string | null; end_date: string | null; views: { person_id: number | null; mine: boolean; budget: { id: number; amount_cents: number } | null; advance: { cents: number }; days: Day[] }[] };
type Detail = { my_member_id: number; members: { id: number }[] };

const money = (cents: number) => `${Math.trunc(cents / 100).toLocaleString("en-US")}.${String(cents % 100).padStart(2, "0")}`;

export async function tripId(page: Page, name: string): Promise<number> {
  const list = (await apiCall(page, "GET", "/groups/")) as { id: number; name: string }[];
  return list.find((g) => g.name === name)!.id;
}
export const asked = (page: Page, id: number) => apiCall(page, "GET", `/groups/${id}/trip/`) as Promise<Trip>;
const dayNow = (t: Trip, view = 0) => t.views[view].days.find((d) => d.date === today())!;

export async function spend(page: Page, id: number, over: Record<string, unknown> = {}) {
  const me = ((await apiCall(page, "GET", `/groups/${id}/`)) as Detail).my_member_id;
  const body = { description: "Lunch", amount_cents: 1200, date: today(), category: await categoryId(page, "Dining out"), payer_member: me, preset: "equal", ...over };
  return apiCall(page, "POST", `/groups/${id}/expenses/`, body);
}

export async function openTrip(page: Page, id: number) {
  await page.goto(`/g/${id}/expenses`);
  await expect(page.getByTestId("trip-card")).toBeVisible();
}

/** The card equals the API; a new expense takes its amount off, and "No" gives it back but for its share. */
export async function checkFigure(page: Page, layout: Layout) {
  const id = await tripId(page, "Bali");
  await openTrip(page, id);
  const headline = page.getByTestId("trip-headline");
  await expect(headline).toHaveText("You can still spend 30.00 EUR today");
  await expect(page.getByTestId("trip-line").first()).toHaveText("≈ 33.00 USD");
  expect(dayNow(await asked(page, id)).can_spend_cents).toBe(3000);

  await spend(page, id);
  await openTrip(page, id);
  await expect(headline).toHaveText("You can still spend 18.00 EUR today");

  if (layout === "desktop") await page.getByRole("table", { name: "Expenses" }).getByRole("row", { name: /^Lunch,/ }).click();
  else {
    await page.getByTestId("expense-row").filter({ hasText: "Lunch" }).click();
    await page.getByText("More", { exact: true }).click();
  }
  await page.getByRole("group", { name: "Count per day" }).getByRole("button", { name: "No", exact: true }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  // 12.00 of the money left, over six days: 2.00 less today.
  await expect(headline).toHaveText("You can still spend 28.00 EUR today");
  await page.getByRole("button", { name: /Paid in advance/ }).click();
  await expect(page.getByTestId("trip-advance-rows")).toContainText("chosen by hand");
  const now = await asked(page, id);
  const d = dayNow(now);
  await expect(page.getByTestId("trip-advance")).toHaveText(money(now.views[0].advance.cents));
  await expect(page.getByTestId("trip-daily")).toHaveText(money(d.before_cents + d.today_cents));
  await expect(page.getByTestId("trip-total")).toHaveText(money(d.total_cents));
}

/** A trip with nothing set gets dates and two budgets in the settings, and the card appears. */
export async function checkSetting(page: Page, layout: Layout) {
  const id = await tripId(page, "Plain");
  await page.goto(`/g/${id}/settings${layout === "desktop" ? "?section=group" : ""}`);
  const card = page.getByTestId("trip-settings");
  await expect(card).toContainText("No dates set");
  await card.getByRole("button", { name: "Set dates and budget" }).click();
  const form = page.getByTestId("trip-form");
  await form.getByLabel("Last day").fill(today());
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form.getByRole("alert")).toHaveText("Set a start date too.");
  await form.getByLabel("First day").fill(today());
  await form.getByLabel("Budget for everyone").fill("100");
  await form.getByLabel("Budget for me").fill("43.21");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form).toHaveCount(0);
  await expect(card).toContainText("Budget, Everyone: 100.00 EUR");
  await openTrip(page, id);
  // Mine first: 43.21 − my half of the museum's 12.00.
  await expect(page.getByTestId("trip-headline")).toHaveText("You can still spend 37.21 EUR today");
  await page.getByRole("button", { name: "Everyone", exact: true }).click();
  await expect(page.getByTestId("trip-headline")).toHaveText("You can still spend 88.00 EUR today");
  return id;
}

/** Everything of a trip without dates or budget is as before 081: no card, no new field. The one expected change is the "Trip" card in its settings. */
export async function checkNothingSet(page: Page, layout: Layout) {
  const id = await tripId(page, "Plain");
  const answered = page.waitForResponse((r) => r.url().endsWith(`/api/groups/${id}/trip/`));
  await page.goto(`/g/${id}/expenses`);
  await answered;
  await expect(page.getByText("Museum").first()).toBeVisible();
  await expect(page.getByTestId("trip-card")).toHaveCount(0);
  if (layout === "phone") await expect(page.locator("section > *").first()).toHaveAttribute("data-testid", "hero");
  await page.getByRole("button", { name: "Add expense" }).first().click();
  if (layout === "phone") await page.getByText("More", { exact: true }).click();
  await expect(page.getByRole("group", { name: layout === "phone" ? "Split mode" : "Split type" })).toBeVisible();
  await expect(page.getByTestId("per-day")).toHaveCount(0);
  await page.goto(`/g/${id}/settings${layout === "desktop" ? "?section=group" : ""}`);
  await expect(page.getByTestId("trip-settings")).toContainText("No dates set");
}

// ---- screenshots, from the seeded data ----

export async function tripShots(page: Page, layout: Layout) {
  for (const [state, name, text] of [
    ["running", "Bali", "You can still spend 30.00 EUR today"],
    ["overspent", "Lisbon", "Over budget by 30.00 EUR"],
    ["no-budget", "Oslo", "53.00 EUR a day so far"],
    ["before", "Paris", "12 days to go"],
  ]) {
    const id = await tripId(page, name);
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await openTrip(page, id);
      await expect(page.getByTestId("trip-headline")).toHaveText(text);
      await page.waitForLoadState("networkidle");
      await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/081/${layout}-${state}-${scheme}.png`) });
    }
  }
  await page.emulateMedia({ colorScheme: "light" });
  await openTrip(page, await tripId(page, "Bali"));
  await page.getByRole("button", { name: "Edit trip" }).click();
  await expect(page.getByTestId("trip-form")).toBeVisible();
  await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/081/${layout}-form-light.png`) });
}
