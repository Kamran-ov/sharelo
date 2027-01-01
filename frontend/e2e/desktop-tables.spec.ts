import { readFileSync } from "node:fs";
import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { ALICE, apiCall, categoryId, generalCategoryId, HOME, loginAsFixtureUser, resetFixture, seedExpense, today, uploadBank } from "./helpers";

// Ticket 053: the desktop tables at 1440×900 (the `desktop` project; this file sets its own size).
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture("--with-bank-formats"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/053");
const shoot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });

const FULL = readFileSync(path.resolve(process.cwd(), "e2e/fixtures", "splitwise_full_export.csv"), "utf8").replace(/Sam/g, "Alice");
const FULL_FILE = { name: "full.csv", mimeType: "text/csv", buffer: Buffer.from(FULL) };

const table = (page: Page, name: string) => page.getByRole("table", { name });
const dataRows = (page: Page, name: string) => table(page, name).locator("tbody tr[data-row]");

/** A deterministic Revolut export with `n` card payments: distinct days and amounts, so no
 * row is flagged "possibly added" or "imported before". Generated, not committed. */
function revolutCsv(n: number) {
  const lines = ["Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance"];
  for (let i = 0; i < n; i += 1) {
    const day = `2026-${String(1 + Math.floor(i / 28)).padStart(2, "0")}-${String(1 + (i % 28)).padStart(2, "0")}`;
    const cents = 1001 + i;
    const amount = `-${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
    lines.push(`CARD_PAYMENT,Current,${day} 10:00:00,${day} 10:00:30,Shop ${String(i + 1).padStart(3, "0")},${amount},0.00,EUR,COMPLETED,1000.00`);
  }
  return { name: "revolut_200.csv", mimeType: "text/csv", buffer: Buffer.from(lines.join("\n") + "\n") };
}

test("test_bank_review_200_rows_one_table_bulk_category_import", async ({ page }) => {
  // KEY (053): the desktop review is ONE table, never the phone cards.
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  // 060: through Alice's own Revolut format (no built-in banks).
  await uploadBank(page, revolutCsv(200));
  await expect(page.getByTestId("upload-result")).toBeVisible();
  const review = table(page, "Bank rows to review");
  await expect(review).toBeVisible();
  await expect(page.getByTestId("import-summary")).toContainText("200 rows");
  await expect(dataRows(page, "Bank rows to review")).toHaveCount(100);
  await expect(page.getByTestId("page-range")).toContainText("Rows 1–100 of 200");
  // No phone review card anywhere: the phone card is an article with decision buttons.
  await expect(page.locator("article")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Shared$/ })).toHaveCount(0);

  // Select 50 rows, set their category in bulk.
  const boxes = review.locator("tbody tr[data-row] input[type=checkbox][aria-label^='Select']");
  for (let i = 0; i < 50; i += 1) await boxes.nth(i).check();
  const bar = page.getByRole("region", { name: "Selection" });
  await expect(bar).toContainText("50 selected");
  const combo = bar.getByRole("combobox", { name: "Set category" });
  await combo.fill("Groceries");
  await combo.press("ArrowDown");
  await combo.press("Enter");
  await expect(review.locator("tbody tr[data-row]").filter({ hasText: "Groceries" })).toHaveCount(50);
  // The shot shows the bulk bar with its 50 rows and the column headers: back to the top first.
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(bar).toBeInViewport();
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shoot(page, `bank-review-200-bulk-${mode}`);
  }
  await page.emulateMedia({ colorScheme: "light" });

  const started = Date.now();
  await page.getByTestId("import-chosen").click();
  // 200 rows, one commit per row (053 `resolve_chosen`): several seconds on a 4-core box with
  // parallel workers, so the default 5 s failed twice (054, 055; #81).
  await expect(page.getByTestId("import-result")).toContainText("200 added", { timeout: 30_000 });
  console.log(`200-row import: ${Date.now() - started} ms`);

  const groceries = await categoryId(page, "Groceries");
  const bank = (await apiCall(page, "GET", `/groups/${HOME}/expenses/?source=bank&category=${groceries}`)) as { count: number };
  expect(bank.count).toBe(50);
  const all = (await apiCall(page, "GET", `/groups/${HOME}/expenses/?source=bank`)) as { count: number };
  expect(all.count).toBe(200);
});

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
  await table(page, "Expenses").getByRole("button", { name: "Amount (EUR)" }).click();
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
  await coffee.getByRole("button", { name: "Edit Category of Small coffee" }).dblclick();
  const combo = coffee.getByRole("combobox");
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
  await page.getByTestId("splitwise-file").setInputFiles(FULL_FILE);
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

  // The balance panel sits beside the table, not under it: to its right, starting above the
  // table's bottom edge.
  const tableBox = (await table(page, "Preview rows").boundingBox())!;
  const panelBox = (await page.getByTestId("sw-balance-panel").boundingBox())!;
  expect(panelBox.x).toBeGreaterThan(tableBox.x + 400);
  expect(panelBox.y).toBeLessThan(tableBox.y + tableBox.height);
  expect(panelBox.x + panelBox.width).toBeLessThanOrEqual(1440);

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
  await page.getByRole("group", { name: "Show rows" }).getByRole("button", { name: /^All/ }).click();
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shoot(page, `splitwise-csv-preview-${mode}`);
  }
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

const INTESA = path.resolve(process.cwd(), "e2e/fixtures", "intesa_oct.csv");

/** 060: the format editor (Settings › Bank formats › Create) over the Intesa sample. */
async function openIntesaWizard(page: Page) {
  await page.goto("/settings/bank-formats/new");
  const wizard = page.getByTestId("bank-format-editor");
  await wizard.getByLabel("Sample file").setInputFiles(INTESA);
  await expect(wizard.getByLabel("Role of Data contabile")).toBeVisible();
  return wizard;
}

test("test_format_wizard_maps_columns_from_the_table", async ({ page }) => {
  await loginAsFixtureUser(page);
  const wizard = await openIntesaWizard(page);
  // The guesses sit above their own columns in the file table.
  await expect(wizard.getByLabel("Role of Data contabile")).toHaveValue("date");
  await expect(wizard.getByLabel("Role of Dare")).toHaveValue("debit");
  await wizard.getByTestId("format-name").fill("Intesa Sanpaolo");
  // A wrong decimal separator: the preview shows errors and Save stays off.
  await wizard.getByLabel("Decimal separator").selectOption(".");
  await wizard.getByLabel("Thousands separator").selectOption("");
  await expect(wizard.getByTestId("cell-error").first()).toBeVisible();
  await expect(wizard.getByTestId("save-format")).toBeDisabled();
  // Fix it from the settings row; then pick the shop column from its own dropdown.
  await wizard.getByLabel("Decimal separator").selectOption(",");
  await wizard.getByLabel("Thousands separator").selectOption(".");
  await wizard.getByLabel("Role of Causale").selectOption("merchant");
  await expect(wizard.getByLabel("Role of Causale")).toHaveValue("merchant");
  await expect(wizard.getByTestId("cell-error")).toHaveCount(0);
  await expect(wizard.getByTestId("save-format")).toBeEnabled();
  await wizard.getByTestId("save-format").click();
  // 060: saving imports nothing; it returns to Settings › Bank formats.
  await expect(page).toHaveURL(/\/settings\?section=bank-formats$/);
  await expect(page.getByTestId("format-row").filter({ hasText: "Intesa Sanpaolo" })).toBeVisible();
});

test("test_desktop_tables_screenshots", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedThree(page);
  await seedExpense(page, { description: "Dinner", amount_cents: 5000 });
  await seedRule(page);
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });

    await page.goto(`/g/${HOME}/expenses`);
    await expect(dataRows(page, "Expenses")).toHaveCount(4);
    await shoot(page, `expenses-table-${mode}`);
    // A plain cell (My share; 057 made Paid by editable) opens the row; the editable cells start
    // an edit on double-click.
    await dataRows(page, "Expenses").filter({ hasText: "Big rent" }).locator("td").nth(6).click();
    await expect(page.getByRole("dialog", { name: "Edit expense" })).toBeVisible();
    await shoot(page, `expenses-edit-panel-${mode}`);
    await page.keyboard.press("Escape");

    await page.goto(`/g/${HOME}/recurring`);
    await expect(dataRows(page, "Recurring expenses")).toHaveCount(1);
    await shoot(page, `recurring-${mode}`);

    await page.goto(`/g/${HOME}/balances`);
    await table(page, "Who owes whom").getByRole("button", { name: /^Settle/ }).click();
    await expect(page.getByRole("dialog", { name: "Settle up" })).toBeVisible();
    await shoot(page, `balances-settle-panel-${mode}`);

  }
});

test("test_bank_review_and_splitwise_api_preview_screenshots", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, revolutCsv(200));
  await expect(table(page, "Bank rows to review")).toBeVisible();
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shoot(page, `bank-review-${mode}`);
  }

  await page.goto("/import/splitwise");
  await page.getByTestId("sw-key").fill("e2e-good");
  await page.getByTestId("sw-fetch").click();
  await page.getByTestId("sw-tick-7100").check();
  await page.getByTestId("sw-target-existing-7100").check();
  await page.getByTestId("sw-existing-7100").selectOption(String(HOME));
  await page.getByTestId("sw-start").click();
  await page.getByTestId("sw-preview").click();
  await expect(page.getByTestId("sw-balance-panel")).toBeVisible();
  await expect(table(page, "Preview rows")).toBeVisible();
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shoot(page, `splitwise-api-preview-${mode}`);
  }
});
