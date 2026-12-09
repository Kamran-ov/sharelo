import { readFileSync } from "node:fs";
import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { ALICE, apiCall, categoryId, generalCategoryId, HOME, loginAsFixtureUser, resetFixture, seedExpense, today } from "./helpers";

// Ticket 053: the desktop tables at 1440×900 (the `desktop` project; this file sets its own size).
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/053");
const shoot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });

const REAL = readFileSync(path.resolve(process.cwd(), "e2e/fixtures", "splitwise_real.csv"), "utf8").replace(/Sam/g, "Alice");
const REAL_FILE = { name: "real.csv", mimeType: "text/csv", buffer: Buffer.from(REAL) };

const table = (page: Page, name: string) => page.getByRole("table", { name });
const dataRows = (page: Page, name: string) => table(page, name).locator("tbody tr[data-row]");

async function seedThree(page: Page) {
  await seedExpense(page, { description: "Small coffee", amount_cents: 250 });
  await seedExpense(page, { description: "Big rent", amount_cents: 90000 });
  await seedExpense(page, { description: "Mid groceries", amount_cents: 4210, category: await categoryId(page, "Groceries") });
}

test("test_expenses_sort_by_amount_filter_by_category_inline_edit_category", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedThree(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(dataRows(page, "Expenses")).toHaveCount(3);

  // Sort Amount on the server: the first click is descending.
  await table(page, "Expenses").getByRole("button", { name: "Amount" }).click();
  await expect(page).toHaveURL(/sort=-amount/);
  await expect(dataRows(page, "Expenses").first()).toContainText("Big rent");

  // Filter by category through the filter bar: the URL carries it.
  const groceries = await categoryId(page, "Groceries");
  await page.goto(`/g/${HOME}/expenses?category=${groceries}`);
  await expect(dataRows(page, "Expenses")).toHaveCount(1);
  await expect(dataRows(page, "Expenses").first()).toContainText("Mid groceries");

  // Inline edit of the category: double-click, pick, Enter → saved on the server.
  await page.goto(`/g/${HOME}/expenses`);
  const coffee = dataRows(page, "Expenses").filter({ hasText: "Small coffee" });
  await coffee.getByText(/General/).dblclick();
  const combo = page.getByRole("combobox").first();
  await combo.fill("Dining");
  await combo.press("ArrowDown");
  await combo.press("Enter");
  await expect(coffee).toContainText("Dining out");
  await page.reload();
  await expect(dataRows(page, "Expenses").filter({ hasText: "Small coffee" })).toContainText("Dining out");
  const rows = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { results: { description: string; category: number }[] };
  expect(rows.results.find((r) => r.description === "Small coffee")!.category).toBe(await categoryId(page, "Dining out"));
});

test("test_expenses_bulk_delete_with_confirm", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedThree(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(dataRows(page, "Expenses")).toHaveCount(3);
  await page.getByLabel(/^Select .*Small coffee/).check();
  await page.getByLabel(/^Select .*Big rent/).check();
  const bar = page.getByRole("region", { name: "Selection" });
  await expect(bar).toContainText("2 selected");
  await bar.getByRole("button", { name: "Delete" }).click();
  const dialog = page.getByRole("alertdialog");
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(dataRows(page, "Expenses")).toHaveCount(1);
  const left = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { count: number };
  expect(left.count).toBe(1);
});

test("test_splitwise_csv_preview_table_status_filter_and_equal_eur_balances", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/splitwise-import`);
  await page.getByTestId("splitwise-file").setInputFiles(REAL_FILE);
  await expect(page.getByTestId("splitwise-summary")).toContainText("70 rows");
  await page.getByRole("button", { name: "Match people" }).click();
  await page.getByLabel("Match Alex").selectOption("new");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Preview" }).click();
  // The three rows someone paid for themselves: skip them, as 045's default journey does.
  const whoPaid = page.getByLabel(/^Who paid /);
  await expect(whoPaid).toHaveCount(3);
  await whoPaid.nth(0).selectOption("skip");
  await whoPaid.nth(1).selectOption("skip");
  await whoPaid.nth(2).selectOption("skip");
  await expect(page.getByTestId("sw-balance-panel")).toBeVisible();
  await expect(page.getByRole("button", { name: "Import" })).toBeEnabled();

  // The balance panel sits beside the table, not under it.
  const tableBox = (await table(page, "Preview rows").boundingBox())!;
  const panelBox = (await page.getByTestId("sw-balance-panel").boundingBox())!;
  expect(panelBox.x).toBeGreaterThan(tableBox.x + tableBox.width - 1);

  // Every EUR line: Splitwise == import.
  const balances = page.getByTestId("splitwise-balances").locator("tbody tr");
  const n = await balances.count();
  expect(n).toBeGreaterThan(0);
  const lines = await balances.allInnerTexts();
  const cells = await Promise.all(
    Array.from({ length: n }, (_, i) => balances.nth(i).locator("td").allInnerTexts()),
  );
  cells.forEach((c, i) => {
    expect(c[1].replace(/\s*EUR$/, ""), lines[i]).toBe(c[2]);
  });

  await page.getByRole("group", { name: "Show rows" }).getByRole("button", { name: /^Payment/ }).click();
  const shown = dataRows(page, "Preview rows");
  await expect(shown).toHaveCount(1);
  await expect(shown.first()).toContainText("Payment");
  await shoot(page, "splitwise-csv-preview-light");
});

async function seedRule(page: Page) {
  const body = {
    description: "Netflix",
    amount_cents: 1799,
    payer: ALICE,
    category: await generalCategoryId(page),
    split_type: "equal",
    split_params: {},
    frequency: "monthly",
    day_of_month: 5,
    month: null,
    start_date: today(),
    end_date: null,
  };
  return apiCall(page, "POST", `/groups/${HOME}/recurring/`, body);
}

test("test_recurring_pause_inline", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedRule(page);
  await page.goto(`/g/${HOME}/recurring`);
  const rule = dataRows(page, "Recurring expenses").filter({ hasText: "Netflix" });
  await expect(rule).toContainText("Active");
  await rule.getByRole("button", { name: "Pause" }).click();
  await expect(rule).toContainText("Paused");
  await rule.getByRole("button", { name: "Resume" }).click();
  await expect(rule).toContainText("Active");
});

test("test_balances_settle_from_the_table", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Dinner", amount_cents: 5000 });
  await page.goto(`/g/${HOME}/balances`);
  const owes = table(page, "Who owes whom");
  await expect(owes.locator("tbody tr[data-row]")).toHaveCount(1);
  await owes.getByRole("button", { name: /^Settle/ }).click();
  const panel = page.getByRole("dialog", { name: "Settle up" });
  await expect(panel).toBeVisible();
  await panel.getByRole("button", { name: /^(Settle|Save|Record)/ }).click();
  await expect(table(page, "History").locator("tbody tr[data-row]")).toHaveCount(1);
  await expect(owes).toContainText(/settled|No one owes|all square/i);
});
