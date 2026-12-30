import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, drawnAt, HOME, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

// Ticket 052: the desktop shell at 1440×900 (the `desktop` project; this file sets its own size).
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/052");

// 053: the Expenses route is the desktop table now (052 tested it through the phone list inside
// the frame); these checks read the table's rows and keep 052's properties.
const expenseRows = (page: Page) => page.getByRole("table", { name: "Expenses" }).locator("tbody tr[data-row]");

async function expectDesktopShell(page: Page) {
  await expect(page.getByRole("navigation", { name: "Sidebar" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add expense" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Group" })).toHaveCount(0);
}

async function expectPhoneShell(page: Page) {
  await expect(page.getByRole("navigation", { name: "Group" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Sidebar" })).toHaveCount(0);
}

test("test_desktop_1440_has_sidebar_top_bar_and_no_bottom_nav", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expectDesktopShell(page);
  await expect(page.getByRole("banner").getByRole("searchbox", { name: "Search", exact: true })).toBeVisible();
  await expect(page.getByTestId("group-currency")).toHaveText("EUR");
  const main = await page.getByRole("main").boundingBox();
  expect(main!.width).toBeGreaterThan(480);
  const scroll = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(scroll).toBeLessThanOrEqual(1440);
});

test("test_resize_across_1024_keeps_the_page", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/balances`);
  await expectDesktopShell(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await expectPhoneShell(page);
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/balances$`));
  await expect(page.getByRole("navigation", { name: "Group" }).getByRole("link", { name: "Balances" })).toHaveAttribute("aria-current", "page");
  await page.setViewportSize({ width: 1440, height: 900 });
  await expectDesktopShell(page);
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/balances$`));
  await expect(page.getByRole("navigation", { name: "Sidebar" }).getByRole("link", { name: "Balances" })).toHaveAttribute("aria-current", "page");
});

async function savedTimes(page: Page, text: string): Promise<number> {
  return ((await apiCall(page, "GET", `/groups/${HOME}/expenses/?q=${encodeURIComponent(text)}`)) as { summary: { count: number } }).summary.count;
}

// KEY (088): what is open and typed stays while the window crosses 1024 px, in both directions.
test("test_typed_expense_survives_a_narrow_window", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByRole("button", { name: "Add expense" }).click();
  const panel = page.getByRole("dialog", { name: "Add expense" });
  await panel.getByLabel("In one line").fill("24.90 Desk lamp");
  await drawnAt(page, 960);
  await drawnAt(page, 1440);
  await expect(panel.getByLabel("Description")).toHaveValue("Desk lamp");
  await expect(panel.getByLabel(/^Amount/)).toHaveValue("24.90");
  await page.keyboard.press("Control+Enter");
  await expect(expenseRows(page).filter({ hasText: "Desk lamp" })).toBeVisible();
  expect(await savedTimes(page, "Desk lamp")).toBe(1);
});

test("test_typed_expense_on_the_phone_survives_a_wide_window", async ({ page }) => {
  await loginAsFixtureUser(page);
  await drawnAt(page, 390);
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByLabel("Add expense").click();
  const sheet = page.getByRole("dialog", { name: "New expense" });
  await sheet.getByLabel("In one line").fill("24.90 Desk lamp");
  await drawnAt(page, 1440);
  await drawnAt(page, 390);
  await expect(sheet.getByLabel("Description")).toHaveValue("Desk lamp");
  await sheet.getByRole("button", { name: "Save", exact: true }).click();
  await expect(sheet).toHaveCount(0);
  await expect(page.getByText("Desk lamp").first()).toBeVisible();
  await expect.poll(() => savedTimes(page, "Desk lamp")).toBe(1);
});

// Its companion: the layout is only late, never stuck.
test("test_layout_follows_the_window_after_the_panel_closes", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/balances`);
  await page.getByRole("button", { name: "Add expense" }).click();
  const panel = page.getByRole("dialog", { name: "Add expense" });
  await expect(panel).toBeVisible();
  await drawnAt(page, 960);
  await expect(page.locator("[data-layout=desktop]")).toBeVisible();
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `../088/desktop-panel-at-960-${mode}.png`) });
  }
  await panel.getByRole("button", { name: "Close" }).click();
  await expectPhoneShell(page);
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/balances$`));
  await drawnAt(page, 1440);
  await expectDesktopShell(page);
});

test("test_add_expense_with_the_keyboard_only", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expectDesktopShell(page);
  await page.keyboard.press("n");
  const panel = page.getByRole("dialog", { name: "Add expense" });
  await expect(panel.getByLabel("In one line")).toBeFocused(); // 069: one line instead of two fields
  await page.keyboard.type("24.90 Desk lamp");
  await expect(panel.getByLabel(/^Amount/)).toHaveValue("24.90");
  await expect(panel.getByLabel("Description")).toHaveValue("Desk lamp");
  await page.keyboard.press("Control+Enter");
  await expect(panel).toHaveCount(0);
  await expect(page.getByRole("status")).toContainText("Saved");
  await expect(expenseRows(page).filter({ hasText: "Desk lamp" })).toBeVisible();
});

test("test_shortcut_list_opens_with_question_mark", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expectDesktopShell(page);
  await page.keyboard.press("Shift+?");
  const list = page.getByRole("alertdialog", { name: "Keyboard shortcuts" });
  await expect(list).toBeVisible();
  await expect(list.getByText("Add expense")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(list).toHaveCount(0);
});

test("test_g_then_b_goes_to_balances", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expectDesktopShell(page);
  await page.keyboard.press("g");
  await page.keyboard.press("b");
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/balances$`));
  // Typing in a field never triggers a shortcut.
  await page.getByRole("banner").getByRole("searchbox", { name: "Search", exact: true }).focus();
  await page.keyboard.type("gn");
  await expect(page.getByRole("dialog", { name: "Add expense" })).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/balances$`));
});

test("test_sidebar_collapse_survives_reload", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await expect(page.getByRole("navigation", { name: "Sidebar" })).toHaveAttribute("data-collapsed", "true");
  await page.reload();
  await expect(page.getByRole("navigation", { name: "Sidebar" })).toHaveAttribute("data-collapsed", "true");
  await page.getByRole("button", { name: "Expand sidebar" }).click();
  await expect(page.getByRole("navigation", { name: "Sidebar" })).toHaveAttribute("data-collapsed", "false");
});

test("test_search_from_the_top_bar_opens_results_in_the_main_area", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Desk lamp", amount_cents: 2490 });
  await seedExpense(page, { description: "Groceries", amount_cents: 3120 });
  await page.goto(`/g/${HOME}/expenses`);
  await expect(expenseRows(page)).toHaveCount(2);
  await page.keyboard.press("/");
  await expect(page.getByRole("banner").getByRole("searchbox", { name: "Search", exact: true })).toBeFocused();
  await page.keyboard.type("lamp");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/expenses\?q=lamp$/);
  await expect(expenseRows(page)).toHaveCount(1);
  await expect(expenseRows(page)).toContainText("Desk lamp");
});

test("test_row_click_opens_the_edit_panel_and_saves", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Desk lamp", amount_cents: 2490 });
  await page.goto(`/g/${HOME}/expenses`);
  // My share: a plain cell (057 made Paid by editable in place; an editable cell does not open the row).
  await expenseRows(page).filter({ hasText: "Desk lamp" }).locator("td").nth(6).click();
  const panel = page.getByRole("dialog", { name: "Edit expense" });
  await expect(panel).toHaveAttribute("aria-modal", "false");
  await panel.getByLabel("Description").fill("Desk lamp (LED)");
  await page.keyboard.press("Control+Enter");
  await expect(panel).toHaveCount(0);
  await expect(expenseRows(page).filter({ hasText: "Desk lamp (LED)" })).toBeVisible();
});

for (const mode of ["light", "dark"] as const) {
  test(`test_desktop_screenshots (${mode})`, async ({ page }) => {
    const snap = (name: string) => page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
    await page.emulateMedia({ colorScheme: mode });
    await loginAsFixtureUser(page);
    await seedExpense(page, { description: "Pizza", amount_cents: 4210 });
    await seedExpense(page, { description: "Groceries", amount_cents: 3120, preset: "personal" });
    await page.goto("/groups");
    await expect(page.getByRole("heading", { name: "Groups", exact: true })).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    await snap("shell-home");
    await page.goto(`/g/${HOME}/expenses`);
    await expect(expenseRows(page)).toHaveCount(2);
    await snap("shell-group");
    await page.getByRole("button", { name: "Add expense" }).click();
    const panel = page.getByRole("dialog", { name: "Add expense" });
    await panel.getByLabel(/^Amount/).fill("12.50");
    await panel.getByLabel("Description").fill("Desk lamp");
    await snap("add-expense-panel");
    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);
    await page.keyboard.press("Shift+?");
    await expect(page.getByRole("alertdialog", { name: "Keyboard shortcuts" })).toBeVisible();
    await snap("shortcut-list");
    await page.keyboard.press("Escape");
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect(page.getByRole("navigation", { name: "Sidebar" })).toBeVisible();
    await snap("shell-group-1280");
  });
}
