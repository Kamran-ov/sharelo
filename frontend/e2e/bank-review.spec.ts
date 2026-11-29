import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, balances, categoryId, expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, seedExpense, shot } from "./helpers";

// Ticket 040: "added by hand?" Link, filter chips, bulk accept. Fixture: revolut_review.csv
// (Esselunga 45.20 on 2 Oct, Farmacia Centrale 12.00 on 3 Oct, Transfer to Bea 100.00 on 4 Oct).

test.beforeEach(() => resetFixture());

const snap = (page: Page, info: TestInfo, suffix = "") => shot(page, info, "040", suffix);
const fixture = (name: string) => path.resolve(process.cwd(), "e2e/fixtures", name);
const bankRow = (page: Page, shop: string) => page.getByTestId("bank-row").filter({ hasText: shop });

async function upload(page: Page) {
  await page.goto(`/g/${HOME}/bank-import`);
  await page.getByLabel(/Revolut or Wise statement/).setInputFiles(fixture("revolut_review.csv"));
  await expect(page.getByTestId("upload-result")).toBeVisible();
}

async function rule(page: Page, text: string) {
  await apiCall(page, "POST", `/groups/${HOME}/shop-rules/`, { match_text: text, category: await categoryId(page, "Groceries"), preset: "half" });
}

test("test_flagged_row_links_to_hand_typed_expense", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  // Typed on the phone the day before the bank booked it.
  await seedExpense(page, { description: "Esselunga", amount_cents: 4520, date: "2026-10-01" });
  const before = await balances(page);
  await upload(page);
  const essel = bankRow(page, "Esselunga");
  await expect(essel.getByTestId("possibly-recorded")).toHaveText(/Looks like Esselunga · 1 Oct you added by hand/);
  await expect(page.getByTestId("chip-possibly_added")).toContainText("1");
  await expectNoHorizontalScroll(page);
  await essel.scrollIntoViewIfNeeded();
  await snap(page, testInfo, "-flagged");

  await essel.getByRole("button", { name: "Link" }).click();
  await expect(essel.getByTestId("result-line")).toHaveText("Linked to Esselunga");
  expect(await balances(page)).toEqual(before);

  await page.getByRole("link", { name: "Back to expenses" }).click();
  await expect(page.getByTestId("expense-row")).toHaveCount(1);
});

test("test_chips_show_counts_and_filter", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await rule(page, "Esselunga");
  await upload(page);
  await bankRow(page, "Transfer to Bea").getByRole("button", { name: "Skip" }).click();
  await expect(bankRow(page, "Transfer to Bea").getByTestId("result-line")).toHaveText("Skipped");
  await expect(page.getByTestId("chip-to_review")).toContainText("2");
  await expect(page.getByTestId("chip-suggested")).toContainText("1");
  await expect(page.getByTestId("chip-possibly_added")).toContainText("0");
  await expect(page.getByTestId("chip-done")).toContainText("0");
  await expect(page.getByTestId("chip-skipped")).toContainText("1");

  await page.getByTestId("chip-suggested").click();
  await expect(page).toHaveURL(/state=suggested/);
  await expect(page.getByTestId("bank-row")).toHaveCount(1);
  await expect(page.getByTestId("bank-row")).toContainText("Esselunga");
  await expectNoHorizontalScroll(page);
  await snap(page, testInfo, "-chips");

  await page.getByTestId("chip-skipped").click();
  await expect(page.getByTestId("bank-row")).toHaveCount(1);
  await page.getByTestId("bank-row").getByRole("button", { name: "Undo" }).click();
  await expect(page.getByTestId("chip-skipped")).toContainText("0");
  await expect(page.getByTestId("chip-to_review")).toContainText("3");
});

test("test_bulk_accept_confirms_and_reports", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await rule(page, "Esselunga");
  await rule(page, "Farmacia");
  await upload(page);
  const accept = page.getByTestId("bulk-accept");
  await expect(accept).toHaveText("Accept 2 from your rules (57.20)");
  await accept.click();
  const confirm = page.getByTestId("bulk-confirm");
  await expect(confirm).toContainText("Add 2 expenses, 57.20 in total, each with its suggested category and split.");
  await snap(page, testInfo, "-confirm");

  // Another tab decides Farmacia while the confirm is open.
  const list = (await apiCall(page, "GET", `/groups/${HOME}/bank-rows/`)) as { rows: { id: number; description: string }[] };
  const farmacia = list.rows.find((r) => r.description === "Farmacia Centrale")!;
  await apiCall(page, "POST", `/groups/${HOME}/bank-rows/${farmacia.id}/resolve`, { decision: "skip" });

  await confirm.getByRole("button", { name: "Add 2" }).click();
  const result = page.getByTestId("bulk-result");
  await expect(result).toContainText("1 added · 45.20");
  await expect(result.getByTestId("bulk-refused")).toHaveText("Farmacia Centrale · already decided");
  await snap(page, testInfo, "-result");
  await result.getByRole("button", { name: "Done" }).click();

  await page.getByTestId("chip-done").click();
  await expect(page.getByTestId("bank-row")).toHaveCount(1);
  await expect(page.getByTestId("result-line")).toHaveText("Shared · Esselunga · Groceries");
});
