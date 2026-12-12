import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 061 (desktop, 1440×900): the same file in the review table — one row per payment,
// parts behind a toggle, Split → two rows imported as two expenses.

test.beforeEach(() => resetFixture("--with-split-payments"));

const fixture = path.resolve(process.cwd(), "e2e/fixtures/wise_split_payments.csv");
const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/061");
const tableRows = (page: Page) => page.getByRole("table", { name: "Bank rows to review" }).locator("tr[data-row]");
const rowOf = (page: Page, shop: string) => tableRows(page).filter({ hasText: shop });

async function both(page: Page, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `desktop-${mode}-${name}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

test("test_desktop_merged_payments_are_one_row_and_split_imports_two", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, fixture, "Wise split");
  await expect(tableRows(page)).toHaveCount(6);
  await expect(page.getByTestId("last-upload")).toHaveText("Last upload: 1 identical line skipped");
  const pho = rowOf(page, "Pho Corner");
  await expect(pho.getByTestId("row-amount")).toHaveText("660,000.00 VND= 21.46 EUR");
  await page.getByTestId("last-upload").scrollIntoViewIfNeeded();
  await both(page, "collapsed");
  await pho.getByTestId("payment-toggle").click();
  await expect(pho.getByTestId("payment-parts")).toContainText("20.71 EUR");
  await page.getByTestId("import-summary").scrollIntoViewIfNeeded();
  await both(page, "expanded");

  await pho.getByRole("button", { name: "Split into 2 rows" }).click();
  await expect(rowOf(page, "Pho Corner")).toHaveCount(2);
  await expect(tableRows(page)).toHaveCount(7);
  // Import only the two parts: every other row excluded.
  for (const shop of ["Banh Mi Stall", "ATM Silom", "Sofia Market", "Bar Roma", "Esselunga"]) {
    await rowOf(page, shop).getByRole("checkbox", { name: `Include ${shop}` }).uncheck();
  }
  await page.getByTestId("import-chosen").click();
  await expect(page.getByTestId("import-result")).toContainText("2 added");
  const made = (await apiCall(page, "GET", `/groups/${HOME}/expenses/?q=Pho`)) as { results: { description: string; original_amount_cents: number }[] };
  expect(made.results.map((e) => [e.description, e.original_amount_cents]).sort()).toEqual([
    ["Pho Corner (part 1/2)", 2257100],
    ["Pho Corner (part 2/2)", 2071],
  ]);
});
