import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 061 (phone): wise_split_payments.csv holds four card payments each paid from two
// balances, two ordinary lines and one line repeating an earlier one. Review shows 4 merged
// rows + 2 ordinary ones and the skipped identical line; Split → two expenses with the parts.

test.beforeEach(() => resetFixture("--with-split-payments"));

const fixture = path.resolve(process.cwd(), "e2e/fixtures/wise_split_payments.csv");
const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/061");
const card = (page: Page, shop: string) => page.getByTestId("bank-row").filter({ hasText: shop });

async function both(page: Page, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `phone-${mode}-${name}.png`), fullPage: true });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

test("test_merged_payments_show_as_one_row_and_split_makes_two_expenses", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, fixture, "Wise split");
  await expect(page.getByTestId("upload-result")).toContainText("10 new to review");
  await expect(page.getByTestId("bank-row")).toHaveCount(6);
  await expect(page.getByTestId("last-upload")).toHaveText("Last upload: 1 identical line skipped");
  await expect(page.getByTestId("payment-merged")).toHaveCount(4);

  const pho = card(page, "Pho Corner");
  await expect(pho.getByTestId("row-amount")).toHaveText("660,000.00 VND= 21.46 EUR");
  await expect(pho.getByTestId("payment-merged")).toContainText("Paid from 2 balances");
  await expectNoHorizontalScroll(page);
  await both(page, "collapsed");

  await pho.getByTestId("payment-toggle").click();
  await expect(pho.getByTestId("payment-parts")).toContainText("22,571.00 VND");
  await expect(pho.getByTestId("payment-parts")).toContainText("20.71 EUR");
  await pho.scrollIntoViewIfNeeded();
  await expectNoHorizontalScroll(page);
  await both(page, "expanded");

  // A reload keeps the notice: it is read from the list, not from the upload's answer.
  await page.reload();
  await expect(page.getByTestId("last-upload")).toHaveText("Last upload: 1 identical line skipped");

  await card(page, "Pho Corner").getByTestId("payment-toggle").click();
  await card(page, "Pho Corner").getByRole("button", { name: "Split into 2 rows" }).click();
  await expect(card(page, "Pho Corner")).toHaveCount(2);
  await expect(card(page, "Pho Corner").getByTestId("payment-part")).toHaveText(["part 1/2", "part 2/2"]);
  for (const i of [0, 1]) {
    const part = card(page, "Pho Corner").nth(i);
    await part.getByRole("button", { name: "Personal" }).click();
    await expect(part.getByTestId("result-line")).toBeVisible();
  }
  const made = (await apiCall(page, "GET", `/groups/${HOME}/expenses/?q=Pho`)) as {
    results: { description: string; amount_cents: number; original_amount_cents: number; original_currency: string }[];
  };
  expect(made.results.map((e) => [e.description, e.original_amount_cents, e.original_currency]).sort()).toEqual([
    ["Pho Corner (part 1/2)", 2257100, "VND"],
    ["Pho Corner (part 2/2)", 2071, "EUR"],
  ]);
});

test("test_merged_payment_imports_as_one_expense", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, fixture, "Wise split");
  const pho = card(page, "Pho Corner");
  await pho.getByRole("button", { name: "Personal" }).click();
  await expect(pho.getByTestId("result-line")).toBeVisible();
  const made = (await apiCall(page, "GET", `/groups/${HOME}/expenses/?q=Pho`)) as {
    results: { amount_cents: number; original_amount_cents: number; original_currency: string }[];
  };
  expect(made.results.map((e) => [e.amount_cents, e.original_amount_cents, e.original_currency])).toEqual([[2146, 66000000, "VND"]]);
});
