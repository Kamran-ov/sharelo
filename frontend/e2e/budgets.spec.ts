import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { categoryId, expectNoHorizontalScroll, HOME, homeScope, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

// 051: these journeys are Home Insights; the tab now opens "This group" by default.
test.beforeEach(({ page }) => homeScope(page));

// Ticket 029. Budgets apply from the month they are made in, so the spec seeds its spending
// today and opens the current month: nothing here moves with the clock.
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/029");

async function snap(page: Page, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

async function addBudget(page: Page, category: string, amount: string) {
  await page.getByRole("button", { name: "Add budget" }).click();
  await page.getByLabel("Budget category").selectOption({ label: category });
  await page.getByRole("form", { name: "New budget" }).getByLabel("Monthly limit").fill(amount);
  await page.getByRole("form", { name: "New budget" }).getByRole("button", { name: "Save" }).click();
}

async function setLimit(page: Page, label: string, amount: string) {
  await page.goto(`/g/${HOME}/settings`);
  const row = page.getByTestId("budget").filter({ hasText: label });
  await row.getByRole("button", { name: "Edit" }).click();
  const form = page.getByRole("form", { name: `Edit budget ${label}` });
  await form.getByLabel("Monthly limit").fill(amount);
  await form.getByRole("button", { name: "Save" }).click();
  await expect(row).toContainText(`${amount} a month`);
}

async function start(page: Page) {
  await loginAsFixtureUser(page);
  // 50/50 between Alice and Bea, both profiles: our shares are the whole 312.80.
  await seedExpense(page, { description: "Market", amount_cents: 31280, category: await categoryId(page, "Groceries") });
  await page.goto(`/g/${HOME}/settings`);
}

const budgetsCard = (page: Page) => page.getByRole("region", { name: "Budgets" });

test("test_create_budget_in_settings_and_see_the_bar_on_insights", async ({ page }) => {
  await start(page);
  await addBudget(page, "Groceries", "400");
  await expect(page.getByTestId("budget")).toHaveText(/Food and drink › Groceries · 400\.00 a month/);
  await snap(page, "Settings-budgets");

  await page.goto(`/g/${HOME}/insights`);
  const card = budgetsCard(page);
  await expect(card).toBeVisible();
  const row = card.getByTestId("budget-row");
  await expect(row).toContainText("312.80 / 400.00");
  await expect(row.getByTestId("budget-state")).toHaveText("78.2%");
  await expect(row).toHaveAttribute("data-state", "ok");
  const headings = await page.getByRole("heading", { level: 2 }).allTextContents();
  expect(headings.slice(0, 3)).toEqual(["Insights", "Look ahead", "Budgets"]); // 080 put its card between them
  await expectNoHorizontalScroll(page);
  await snap(page, "Insights-budget-ok");
});

test("test_warning_state_shows_icon_and_almost_used", async ({ page }) => {
  await start(page);
  await addBudget(page, "Groceries", "400");
  await setLimit(page, "Food and drink › Groceries", "390.00");
  await page.goto(`/g/${HOME}/insights`);
  const row = budgetsCard(page).getByTestId("budget-row");
  await expect(row).toHaveAttribute("data-state", "warning");
  await expect(row.getByTestId("budget-state")).toHaveText("80.2% · almost used");
  await expect(row.getByTestId("budget-state").locator("svg")).toBeVisible();
  await snap(page, "Insights-budget-warning");
});

test("test_over_state_shows_icon_and_over_by", async ({ page }) => {
  await start(page);
  await addBudget(page, "Groceries", "400");
  await setLimit(page, "Food and drink › Groceries", "289.70");
  await page.goto(`/g/${HOME}/insights`);
  const row = budgetsCard(page).getByTestId("budget-row");
  await expect(row).toHaveAttribute("data-state", "over");
  await expect(row.getByTestId("budget-state")).toHaveText("107.9% · over by 23.10");
  await expect(row.getByTestId("budget-state").locator("svg")).toBeVisible();
  await expect(row.getByRole("img")).toHaveAttribute("aria-label", /over by 23\.10/);
  await expectNoHorizontalScroll(page);
  await snap(page, "Insights-budget-over");
});

test("test_category_page_shows_its_budget_bar", async ({ page }) => {
  await start(page);
  await addBudget(page, "Food and drink (all)", "300");
  await page.goto(`/g/${HOME}/insights`);
  await page.getByRole("link", { name: "Food and drink: 312.80" }).click();
  const card = page.getByRole("region", { name: "Budget", exact: true });
  await expect(card.getByTestId("budget-row")).toContainText("312.80 / 300.00");
  await expect(card.getByTestId("budget-state")).toHaveText("104.2% · over by 12.80");
  await expectNoHorizontalScroll(page);
  await snap(page, "InsightsCategory-budget");
});

test("test_delete_budget_removes_the_card", async ({ page }) => {
  await start(page);
  await addBudget(page, "Groceries", "400");
  await page.getByTestId("budget").getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete it" }).click();
  await expect(page.getByTestId("budget")).toHaveCount(0);
  await page.goto(`/g/${HOME}/insights`);
  await expect(page.getByTestId("hero-total")).toBeVisible();
  await expect(budgetsCard(page)).toHaveCount(0);
});
