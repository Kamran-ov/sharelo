import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, balances, HOME, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

// Ticket 057: the desktop expenses table — sort on every column remembered per device, the amount
// range and split filters, and Paid by / Amount edited in place.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/057");
async function snap(page: Page, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

const table = (page: Page) => page.getByRole("table", { name: "Expenses" });
const rows = (page: Page) => table(page).locator("tbody tr[data-row]");
const BEA = 2;

test("test_sort_by_amount_survives_a_reload", async ({ page }) => {
  await loginAsFixtureUser(page);
  for (const [description, amount_cents] of [["Apples", 1000], ["Boots", 5000], ["Candles", 300]] as const) await seedExpense(page, { description, amount_cents });
  await page.goto(`/g/${HOME}/expenses`);
  await expect(rows(page)).toHaveCount(3);
  await table(page).getByRole("button", { name: /^Amount/ }).click();
  await expect(rows(page).first()).toContainText("Boots");
  await expect(rows(page).last()).toContainText("Candles");
  // A reload of the plain URL (no sort in it) keeps the order: remembered on this device.
  await page.goto(`/g/${HOME}/expenses`);
  await expect(rows(page).first()).toContainText("Boots");
  await expect(table(page).getByRole("columnheader", { name: /^Amount/ })).toHaveAttribute("aria-sort", "descending");
  // Paid by sorts too (server side): every row was paid by Alice, ties by id.
  await table(page).getByRole("button", { name: /^Paid by/ }).click();
  await expect(page).toHaveURL(/sort=-payer/);
  await expect(rows(page)).toHaveCount(3);
});

test("test_inline_amount_saves_and_the_balance_updates", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Dinner", amount_cents: 1000 });
  expect((await balances(page)).transfers).toEqual([{ from_member: BEA, to_member: 1, amount_cents: 500 }]);
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByRole("button", { name: "Edit Amount of Dinner" }).dblclick();
  const input = page.getByRole("textbox", { name: "Amount of Dinner" });
  await input.fill("30.00");
  await input.press("Enter");
  await expect(rows(page).first()).toContainText("30.00");
  expect((await balances(page)).transfers).toEqual([{ from_member: BEA, to_member: 1, amount_cents: 1500 }]);
  await page.goto(`/g/${HOME}/balances`);
  await expect(page.getByText("15.00").first()).toBeVisible();
});

test("test_paid_by_dropdown_changes_the_payer_and_flips_the_balance", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Taxi", amount_cents: 2000 });
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByRole("button", { name: "Edit Paid by of Taxi" }).dblclick();
  const select = page.getByRole("combobox", { name: "Paid by of Taxi" });
  await expect(select).toBeFocused();
  await snap(page, "desktop-paid-by-editor");
  await select.selectOption({ label: "Bea" });
  // The open select lists "Bea" too: wait for the saved cell, not the row text.
  await expect(select).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Edit Paid by of Taxi" })).toHaveText("Bea");
  const taxi = ((await apiCall(page, "GET", `/groups/${HOME}/expenses/?q=Taxi`)) as { results: { payers: unknown; splits: unknown; split_type: string }[] }).results[0];
  expect(taxi.payers).toEqual([{ member: BEA, paid_cents: 2000 }]);
  expect(taxi.split_type).toBe("equal");
  expect((await balances(page)).transfers).toEqual([{ from_member: 1, to_member: BEA, amount_cents: 1000 }]);
});

test("test_amount_range_and_split_filter_total_the_visible_rows", async ({ page }) => {
  await loginAsFixtureUser(page);
  const personal = { preset: "personal" };
  await seedExpense(page, { description: "Laptop", amount_cents: 120000, ...personal });
  await seedExpense(page, { description: "Shoes", amount_cents: 9000, ...personal });
  await seedExpense(page, { description: "Groceries run", amount_cents: 5000 });
  await seedExpense(page, { description: "Coffee", amount_cents: 300, ...personal });
  await page.goto(`/g/${HOME}/expenses`);
  await expect(rows(page)).toHaveCount(4);
  const bar = page.getByRole("search", { name: "Filters" });
  await bar.getByLabel(/^Split filter/).click();
  // The box is controlled by the URL, which updates after the click (in a transition): click and
  // then wait for it, because check() reads the state at once (red on develop at 1ab3bc2 too).
  await bar.getByRole("checkbox", { name: "Personal" }).click();
  await expect(bar.getByRole("checkbox", { name: "Personal" })).toBeChecked();
  await expect(page).toHaveURL(/split_type=personal/);
  await expect(rows(page)).toHaveCount(3);
  // Bounds come from the rows matching the other filters (the split filter): 3.00 – 1,200.00.
  await expect(bar.getByLabel("Lowest amount", { exact: true })).toHaveAttribute("placeholder", "3.00");
  await expect(bar.getByLabel("Highest amount", { exact: true })).toHaveAttribute("placeholder", "1,200.00");
  await bar.getByLabel("Lowest amount", { exact: true }).fill("50");
  await bar.getByLabel("Lowest amount", { exact: true }).press("Enter");
  await expect(page).toHaveURL(/min_amount=5000/);
  await expect(rows(page)).toHaveCount(2);
  await expect(page.getByTestId("footer-total")).toHaveText("Total 1,290.00 EUR");
  await bar.getByLabel(/^Split filter/).click(); // close the popover for the picture
  await snap(page, "desktop-amount-range-split-filter");
});
