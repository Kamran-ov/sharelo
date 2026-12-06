import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, homeScope, loginAsFixtureUser, resetFixture } from "./helpers";

// 051: these journeys are Home Insights; the tab now opens "This group" by default.
test.beforeEach(({ page }) => homeScope(page));

// Figures from `e2e_reset --with-insights` (literal dates; see backend e2e_reset.INSIGHTS_HOME).
test.beforeEach(() => resetFixture("--with-insights"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/027");
const MODES = ["light", "dark"] as const;

async function snap(page: Page, name: string, fullPage = false) {
  // A full-page capture would paint the sticky bottom nav over the middle of the page.
  if (fullPage) await page.addStyleTag({ content: 'nav[aria-label="Group"] { position: static !important; }' });
  for (const mode of MODES) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`), fullPage });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

async function openInsights(page: Page, query = "view=month&period=2026-11") {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/insights?${query}`);
  await expect(page.getByTestId("hero-total")).toBeVisible();
}

const card = (page: Page, name: string) => page.getByRole("region", { name });

test("test_month_view_shows_every_card", async ({ page }) => {
  await openInsights(page);
  await expect(page.getByTestId("hero-total")).toHaveText("1,672.80");
  await expect(page.getByTestId("hero-subtitle")).toHaveText("spent in November · 66.20 more than October");
  await expect(page.getByRole("link", { name: "Food and drink: 486.40" })).toBeVisible();
  await expect(card(page, "Fixed vs flexible")).toContainText("Fixed 950.00");
  await expect(card(page, "Fixed vs flexible")).toContainText("Flexible 722.80");
  await expect(page.getByTestId("change-row")).toHaveText([/Food and drink\s*\+76\.40/, /Transportation\s*−74\.00/, /Utilities\s*\+63\.80\s*new/]);
  await expect(card(page, "Last 6 months").getByRole("img", { name: "2026-11: 1,672.80" })).toBeVisible();
  await expect(card(page, "Year over year").getByRole("img", { name: "2026: 4,899.40" })).toBeVisible();
  await expect(card(page, "Trips this year")).toContainText("Rome trip");
  await expect(card(page, "Trips this year")).toContainText("July · 5 days");
  await expect(card(page, "Trips this year")).toContainText("324.00 / day");
  await expect(page.getByRole("navigation", { name: "Group" }).getByRole("link")).toHaveText(["Expenses", "Balances", "Insights", "Recurring", "Settings"]);
  await expectNoHorizontalScroll(page);
  await snap(page, "InsightsMonth", true);
});

test("test_switch_to_last_year_changes_subtitle_and_biggest_changes", async ({ page }) => {
  await openInsights(page);
  await page.getByRole("button", { name: "vs Nov 2025" }).click();
  await expect(page.getByTestId("hero-subtitle")).toHaveText("spent in November · 372.80 more than November 2025");
  await expect(page.getByRole("heading", { name: "Biggest changes vs November 2025" })).toBeVisible();
  await expect(page.getByTestId("change-row")).toHaveText([/Transportation\s*\+172\.60\s*new/, /Food and drink\s*\+86\.40\s*\+22%/, /Utilities\s*\+63\.80\s*new/]);
  await page.reload();
  await expect(page.getByRole("button", { name: "vs Nov 2025" })).toHaveAttribute("aria-pressed", "true"); // remembered
  await expectNoHorizontalScroll(page);
  await snap(page, "InsightsMonth-vs-last-year");
});

test("test_year_view", async ({ page }) => {
  await openInsights(page);
  await page.getByRole("button", { name: "Year" }).click();
  await expect(page.getByTestId("period")).toHaveText("2026");
  await expect(page.getByTestId("hero-total")).toHaveText("4,899.40");
  await expect(card(page, "Month by month").getByRole("img", { name: "2026-07: 1,620.00" })).toBeVisible();
  const rome = page.getByRole("link", { name: "Rome trip: 1,620.00" });
  await expect(rome.getByText("trip", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Biggest changes vs last year" })).toBeVisible();
  await expectNoHorizontalScroll(page);
  await snap(page, "InsightsYear", true);
});

test("test_tap_food_and_drink_opens_level_two", async ({ page }) => {
  await openInsights(page);
  await page.getByRole("link", { name: "Food and drink: 486.40" }).click();
  await expect(page.getByRole("heading", { name: "Food and drink" })).toBeVisible();
  await expect(page.getByTestId("hero-subtitle")).toHaveText("29% of November · 76.40 more than October");
  // 032: sub-category rows are links to the filtered expense list
  await expect(page.getByRole("link", { name: "Groceries: 312.80" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Dining out: 173.60" })).toBeVisible();
  await expect(page.getByTestId("top-row")).toHaveText([/Pizza night\s*Dining out · 18 Nov\s*173\.60/, /Esselunga\s*Groceries · 6 Nov\s*168\.20/, /Carrefour\s*Groceries · 13 Nov\s*144\.60/]);
  await card(page, "Sub-categories").getByRole("button", { name: "Show as table" }).click();
  await expect(card(page, "Sub-categories").getByRole("table")).toContainText("312.80");
  await expectNoHorizontalScroll(page);
  await snap(page, "InsightsCategory", true);
  await page.getByRole("link", { name: "Back to Insights" }).click();
  await expect(page.getByTestId("period")).toHaveText("November 2026");
});

test("test_sub_category_opens_its_expenses_with_the_same_share", async ({ page }) => {
  // 032: the list's "our share" equals the figure tapped (trips as lines: main group only)
  await openInsights(page);
  await page.getByRole("link", { name: "Food and drink: 486.40" }).click();
  await page.getByRole("link", { name: "Groceries: 312.80" }).click();
  await expect(page).toHaveURL(/\/expenses\?from=2026-11-01&to=2026-11-30&category=\d+$/);
  await expect(page.getByTestId("result-bar")).toContainText("our share 312.80");
});

test("test_tap_trip_opens_trip_breakdown", async ({ page }) => {
  await openInsights(page);
  await card(page, "Trips this year").getByRole("link", { name: /Rome trip/ }).click();
  await expect(page.getByRole("heading", { name: "Rome trip" })).toBeVisible();
  await expect(page.getByTestId("hero-total")).toHaveText("1,620.00");
  await expect(page.getByRole("img", { name: "Food and drink: 900.00" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Transportation: 720.00" })).toBeVisible();
  await expect(page.getByTestId("top-row")).toHaveCount(2);
  await expectNoHorizontalScroll(page);
  await snap(page, "InsightsTrip", true);
});

test("test_empty_month", async ({ page }) => {
  await openInsights(page, "view=month&period=2026-09");
  await expect(page.getByText("Nothing spent in September 2026 yet.")).toBeVisible();
  await expect(card(page, "Where it went")).toHaveCount(0);
  await expectNoHorizontalScroll(page);
  await snap(page, "InsightsEmpty");
});
