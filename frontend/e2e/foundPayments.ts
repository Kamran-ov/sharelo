// Shared by the phone and desktop specs of ticket 066. Seed: `e2e_reset --with-found-payments`
// (backend/ledger/management/found_payments_seed.py): dates end a few days before today.
import path from "node:path";

import { expect, type Page } from "@playwright/test";

import { apiCall, HOME, loginAsFixtureUser, resetFixture } from "./helpers";

export type Layout = "phone" | "desktop";
export const PAGE = `/g/${HOME}/recurring`;

export async function openPage(page: Page) {
  await page.goto(PAGE);
  await expect(page.getByRole("button", { name: "Only track Gym" })).toBeVisible();
}

/** The phone shows three suggestions until asked. */
export async function showAll(page: Page, layout: Layout) {
  if (layout === "phone") await page.getByRole("button", { name: /^Show all/ }).click();
}

const amount = (text: string) => /per year ([\d,.]+) ·/.exec(text)![1];
export const yearly = async (page: Page) => amount(await page.getByTestId("subscriptions-year").innerText());

/** Home scope, group Home without a flatmate: both members have profiles and no linked group has
 *  a rule or a tracked payment, so Insights must show the very same figure. */
export async function checkSameTotalInInsights(page: Page, layout: Layout) {
  const here = await yearly(page);
  await page.goto(`/g/${HOME}/insights?scope=home`);
  const card = layout === "phone" ? page.getByTestId("subscriptions-total") : page.getByText(/\/ year ·/);
  await expect(card).toContainText(`${here} / year`);
  await expect(page.getByTestId("subscription-row").first()).toBeVisible();
}

export async function checkTrackDismissReload(page: Page, layout: Layout) {
  await openPage(page);
  await showAll(page, layout);
  const before = await yearly(page);
  await page.getByRole("button", { name: "Only track Netflix" }).click();
  await expect(page.getByRole("button", { name: "Stop tracking Netflix" })).toBeVisible();
  await expect.poll(() => yearly(page)).not.toBe(before);
  await page.getByRole("button", { name: "Cleaner is not recurring" }).click();
  await expect(page.getByRole("button", { name: "Only track Cleaner" })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("button", { name: "Stop tracking Netflix" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Only track Gym" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Only track Cleaner" })).toHaveCount(0);
  await checkSameTotalInInsights(page, layout);
  // The tracked line in Insights opens its own line here.
  await page.getByTestId("subscription-row").filter({ hasText: "Netflix" }).getByRole("link").click();
  await expect(page).toHaveURL(/\/recurring#sub-\d+$/);
  const id = new URL(page.url()).hash.slice(1);
  await expect(page.locator(`#${id}`)).toHaveAttribute("data-highlight", "true");
  await expect(page.locator(`#${id}`)).toContainText("Netflix");
  await page.getByTestId("not-recurring").locator("summary").click();
  await page.getByRole("button", { name: "Suggest Cleaner again" }).click();
  await expect(page.getByRole("button", { name: "Only track Cleaner" })).toBeVisible();
}

export async function checkRuleFromSuggestion(page: Page) {
  await openPage(page);
  const before = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { summary: { count: number } };
  await page.getByRole("button", { name: "Create recurring rule for Gym" }).click();
  const form = page.getByRole("dialog", { name: "New recurring expense" });
  await expect(form.getByTestId("bank-warning")).toContainText("A rule would record it a second time");
  await expect(form.getByLabel(/Amount/)).toHaveValue("40.00");
  await expect(form.getByTestId("preview")).toContainText("Next: ");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Only track Gym" })).toHaveCount(0);
  // The rule itself, not its line in Next 30 days (080).
  await expect(page.locator("tr, [data-testid=rule-row]").filter({ hasText: "Gym" })).toBeVisible();
  const rules = (await apiCall(page, "GET", `/groups/${HOME}/recurring/`)) as { description: string; amount_cents: number }[];
  expect(rules.map((r) => [r.description, r.amount_cents])).toEqual([["Gym", 4000]]);
  const after = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { summary: { count: number } };
  expect(after.summary.count).toBe(before.summary.count); // the rule starts after today
}

export async function checkPriceChangeAndStopped(page: Page) {
  await openPage(page);
  await expect(page.getByTestId("price-change")).toHaveText(/^10\.99 → 12\.99 since [A-Z][a-z]+( \d{4})?, \+24\.00 a year$/);
  await expect(page.getByTestId("stopped")).toHaveText(/^Not seen since \d{1,2} [A-Z][a-z]+( \d{4})?\. Not in the yearly total\.$/);
  expect(await yearly(page)).toBe("155.88"); // Spotify 12 × 12.99; Magazine has stopped
  await expect(page.getByText("Esselunga")).toHaveCount(0);
}

const LIMIT_MS = 2000;
const API_LIMIT_MS = 500;

async function time(name: string, limit: number, run: () => Promise<unknown>) {
  const start = Date.now();
  await run();
  const took = Date.now() - start;
  console.log(`066 speed: ${name} ${took} ms`);
  expect(took, name).toBeLessThan(limit);
}

async function timeRecurring(page: Page, n: number, name: string, group: number) {
  await time(`run ${n} Recurring page, ${name}`, LIMIT_MS, async () => {
    await page.goto(`/g/${group}/recurring`);
    await expect(page.getByTestId("subscriptions-year")).toBeVisible();
    if (group === HOME) await expect(page.getByRole("button", { name: "Stop tracking Service A" })).toBeVisible();
  });
  await time(`run ${n} GET subscriptions, ${name}`, API_LIMIT_MS, () => apiCall(page, "GET", `/groups/${group}/subscriptions/`));
}

const expensesIn = async (page: Page, group: number) =>
  ((await apiCall(page, "GET", `/groups/${group}/expenses/`)) as { summary: { count: number } }).summary.count;

/** 5,000 expenses over Home and 8 linked trips, 10 tracked payments in Home (plan §7 "Cost"). */
export async function checkSpeed(page: Page) {
  resetFixture("--many-expenses", "5000", "--tracked-payments", "10");
  await loginAsFixtureUser(page);
  const groups = (await apiCall(page, "GET", "/groups/")) as { id: number; name: string }[];
  const trip = groups.find((g) => g.name === "Trip 1")!.id;
  for (const n of [1, 2, 3]) {
    await timeRecurring(page, n, "Home", HOME);
    await timeRecurring(page, n, "Trip 1", trip);
    await time(`run ${n} Insights, Home`, LIMIT_MS, async () => {
      await page.goto(`/g/${HOME}/insights?scope=home`);
      await expect(page.getByTestId("subscription-row")).toHaveCount(10);
    });
  }
}

/** ONE group of 5,000: the seed puts every second row in Home, so 10,000 rows are asked for. */
export async function checkSpeedOfOneBigGroup(page: Page) {
  resetFixture("--many-expenses", "10000", "--tracked-payments", "10");
  await loginAsFixtureUser(page);
  expect(await expensesIn(page, HOME)).toBeGreaterThanOrEqual(5000);
  for (const n of [1, 2, 3]) await timeRecurring(page, n, "one group of 5,000", HOME);
}

export async function foundShots(page: Page, layout: Layout) {
  const save = async (name: string, fullPage = true) => {
    await page.mouse.move(0, 0);
    await page.waitForLoadState("networkidle");
    if (layout === "phone") await page.addStyleTag({ content: "nav { position: static !important; }" });
    for (const mode of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: mode });
      await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/066/${layout}-${name}-${mode}.png`), fullPage });
    }
    await page.emulateMedia({ colorScheme: "light" });
  };
  await openPage(page);
  await showAll(page, layout);
  await save("found-and-tracked");
  await page.getByRole("button", { name: "Create recurring rule for Gym" }).click();
  await expect(page.getByTestId("bank-warning")).toBeVisible();
  await save("rule-from-payment", layout === "desktop"); // the phone sheet is as tall as the screen
  await page.goto(`/g/${HOME}/insights?scope=home`);
  await expect(page.getByTestId("subscription-row").first()).toBeVisible();
  await save("insights");
  await page.goto("/settings?section=notifications");
  await expect(page.getByText("A subscription changes its price")).toBeVisible();
  await save("notifications");
}
