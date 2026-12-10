import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, categoryId, HOME, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

// Ticket 055: the remaining desktop screens at 1440×900 — Settings (budget edited inline), the
// groups overview, search highlighting and the centred public pages.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/055");

async function snap(page: Page, name: string) {
  await page.mouse.move(0, 0);
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

const thisMonth = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Rome", year: "numeric", month: "2-digit" }).format(new Date());

test("test_settings_change_a_budget_inline_and_it_is_saved", async ({ page }) => {
  await loginAsFixtureUser(page);
  const groceries = await categoryId(page, "Groceries");
  await apiCall(page, "POST", `/groups/${HOME}/budgets/`, { category: groceries, amount_cents: 40000 });
  await page.goto(`/g/${HOME}/settings?section=budgets`);
  const table = page.getByRole("table", { name: "Budgets" });
  await expect(table.getByTestId("budget-limit")).toHaveText("400.00");
  await snap(page, "settings-budgets");
  await table.getByRole("button", { name: /Edit Monthly limit of/ }).dblclick();
  const editor = page.getByRole("textbox", { name: /Monthly limit of/ });
  await editor.fill("450");
  await editor.press("Enter");
  await expect(table.getByTestId("budget-limit")).toHaveText("450.00");
  await page.reload();
  await expect(page.getByRole("table", { name: "Budgets" }).getByTestId("budget-limit")).toHaveText("450.00");
  const status = (await apiCall(page, "GET", `/groups/${HOME}/budgets/status/?month=${thisMonth()}`)) as { rows: { category_id: number; limit_cents: number }[] };
  expect(status.rows.find((r) => r.category_id === groceries)?.limit_cents).toBe(45000);
});

test("test_settings_an_unparseable_budget_limit_sends_nothing", async ({ page }) => {
  await loginAsFixtureUser(page);
  const groceries = await categoryId(page, "Groceries");
  await apiCall(page, "POST", `/groups/${HOME}/budgets/`, { category: groceries, amount_cents: 40000 });
  await page.goto(`/g/${HOME}/settings?section=budgets`);
  const table = page.getByRole("table", { name: "Budgets" });
  await table.getByRole("button", { name: /Edit Monthly limit of/ }).dblclick();
  const editor = page.getByRole("textbox", { name: /Monthly limit of/ });
  await editor.fill("lots");
  await editor.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "Enter an amount" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("table", { name: "Budgets" }).getByTestId("budget-limit")).toHaveText("400.00");
});

test("test_settings_sections_and_members", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/settings`);
  await expect(page.getByTestId("settings-section-members")).toBeVisible();
  const members = page.getByRole("table", { name: "Members" });
  await expect(members.getByTestId("member-status")).toHaveText(["Account", "Account"]);
  await page.getByRole("form", { name: "Add person" }).getByRole("textbox").fill("Pia");
  await page.getByRole("form", { name: "Add person" }).getByRole("button", { name: "Add" }).click();
  await expect(members.getByTestId("member-status")).toHaveText(["Account", "Account", "Placeholder · not joined yet"]);
  await expect(members.getByRole("button", { name: "Copy invite link for Pia" })).toBeVisible();
  await snap(page, "settings-members");
  // 058: a group's settings hold the group's sections; the app's Settings hold the rest.
  for (const key of ["default-splits", "shop-rules", "group"]) {
    await page.getByTestId(`settings-nav-${key}`).click();
    await expect(page).toHaveURL(new RegExp(`section=${key}$`));
    await expect(page.getByTestId(`settings-section-${key}`)).toBeVisible();
  }
  await expect(page.getByTestId("settings-nav-account")).toHaveCount(0);
  // 060: bank formats are the person's own, so they live in the app's Settings, not the group's.
  await expect(page.getByTestId("settings-nav-bank-formats")).toHaveCount(0);
  await page.getByTestId("settings-nav-default-splits").click();
  await snap(page, "settings-categories");
  await page.getByTestId("app-settings-link").click();
  for (const key of ["account", "main-group", "categories", "bank-formats", "imports", "export", "danger"]) {
    await page.getByTestId(`settings-nav-${key}`).click();
    await expect(page).toHaveURL(new RegExp(`/settings\\?section=${key}$`));
    await expect(page.getByTestId(`settings-section-${key}`)).toBeVisible();
  }
  await page.getByTestId("settings-nav-account").click();
  await snap(page, "settings-account");
});

test("test_groups_overview_opens_a_group_and_creates_one_in_the_side_panel", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Dinner", amount_cents: 5000 });
  await page.goto("/groups");
  // 056: the main group has its own table first
  const table = page.getByRole("table", { name: "Main group" });
  const home = table.locator("tbody tr[data-row]").filter({ hasText: "Home" });
  await expect(home.getByTestId("member-count")).toHaveText("2");
  await expect(home.getByTestId("my-balance")).toHaveText("you are owed 25.00");
  await snap(page, "groups-overview");
  await page.getByRole("button", { name: "New group" }).click();
  const panel = page.getByRole("dialog", { name: "New group" });
  await panel.getByLabel("Name").fill("Lisbon");
  await panel.getByRole("button", { name: "Create group" }).click();
  await expect(page).toHaveURL(/\/g\/\d+\/expenses$/);
  await page.goto("/groups");
  // a new group is Active (created today)
  const lisbon = page.getByRole("table", { name: "Active groups" }).locator("tbody tr[data-row]").filter({ hasText: "Lisbon" });
  await expect(lisbon).toContainText("linked to Home");
  await lisbon.click();
  await expect(page).toHaveURL(/\/g\/\d+\/expenses$/);
});

test("test_search_highlights_the_match", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Pizza night" });
  await seedExpense(page, { description: "Rent" });
  await page.goto(`/g/${HOME}/expenses`);
  const search = page.getByRole("banner").getByRole("searchbox", { name: "Search", exact: true });
  await search.fill("pizza");
  await search.press("Enter");
  await expect(page).toHaveURL(/q=pizza/);
  const table = page.getByRole("table", { name: "Expenses" });
  await expect(table.locator("tbody tr[data-row]")).toHaveCount(1);
  await expect(table.locator("mark")).toHaveText(["Pizza"]);
  await snap(page, "search-results");
});

test("test_public_pages_are_centred", async ({ page }) => {
  await page.goto("/login");
  const frame = page.getByTestId("auth-frame");
  const box = await frame.boundingBox();
  expect(box!.width).toBeLessThanOrEqual(440);
  expect(Math.abs(box!.x + box!.width / 2 - 720)).toBeLessThanOrEqual(2);
  await expect(frame.getByLabel("Email")).toBeVisible();
});
