import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAs, loginAsFixtureUser, resetFixture, shot, uploadBank } from "./helpers";

test.beforeEach(() => resetFixture("--with-bank-formats"));

const snap = (page: Page, info: TestInfo, suffix = "") => shot(page, info, "021", suffix);
const fixture = (name: string) => path.resolve(process.cwd(), "e2e/fixtures", name);
const bankRow = (page: Page, shop: string) => page.getByTestId("bank-row").filter({ hasText: shop });

async function openImport(page: Page, file = "revolut_review.csv") {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByRole("link", { name: /Import bank file/ }).click();
  await expect(page).toHaveURL(/\/bank-import$/);
  await uploadBank(page, fixture(file));
  await expect(page.getByTestId("upload-result")).toBeVisible();
}

/** Esselunga → Groceries, remembered, Shared; Farmacia → Personal; Transfer → Skip. */
async function reviewThree(page: Page, info?: TestInfo) {
  await expect(page.getByTestId("bank-row")).toHaveCount(3);
  for (const shop of ["Esselunga", "Farmacia Centrale", "Transfer to Bea"]) {
    await expect(bankRow(page, shop).getByLabel(`Category for ${shop}`)).toHaveValue(/\d+/);
    await expect(bankRow(page, shop).locator("select option:checked")).toHaveText("General");
  }
  const essel = bankRow(page, "Esselunga");
  await essel.getByLabel("Category for Esselunga").selectOption({ label: "Groceries" });
  await expect(essel.getByTestId("split-label")).toHaveText("50/50");
  await essel.getByLabel("Remember for this shop").check();
  if (info) await snap(page, info, "-before");
  await essel.getByRole("button", { name: "Shared" }).click();
  await expect(essel.getByTestId("result-line")).toHaveText("Shared · Esselunga · Groceries · 50/50");
  await bankRow(page, "Farmacia Centrale").getByRole("button", { name: "Personal" }).click();
  await expect(bankRow(page, "Farmacia Centrale").getByTestId("result-line")).toHaveText("Personal · Farmacia Centrale · General");
  await bankRow(page, "Transfer to Bea").getByRole("button", { name: "Skip" }).click();
  await expect(bankRow(page, "Transfer to Bea").getByTestId("result-line")).toHaveText("Skipped");
}

test("test_review_three_rows_with_three_decisions_creates_two_expenses", async ({ page }, testInfo) => {
  await openImport(page);
  await expect(page.getByTestId("upload-result")).toHaveText("3 new to review, 0 already imported");
  await reviewThree(page, testInfo);
  await expectNoHorizontalScroll(page);
  await snap(page, testInfo, "-after");

  await page.getByRole("link", { name: "Back to expenses" }).click();
  const rows = page.getByTestId("expense-row");
  await expect(rows).toHaveCount(2);
  await expect(rows.filter({ hasText: "Esselunga" })).toContainText("Groceries");
  await expect(rows.filter({ hasText: "Esselunga" })).toContainText("45.20");
  await expect(rows.filter({ hasText: "Farmacia Centrale" })).toContainText("personal");
  await expect(page.getByTestId("to-review")).toHaveCount(0);

  await page.goto(`/g/${HOME}/settings`);
  const rule = page.getByTestId("shop-rule");
  await expect(rule).toHaveCount(1);
  await expect(rule).toContainText("Esselunga → Groceries · 50/50");
  await rule.scrollIntoViewIfNeeded();
  await snap(page, testInfo, "-shop-rules");
});

test("test_undo_returns_row_to_pending_and_removes_expense", async ({ page }, testInfo) => {
  await openImport(page);
  const essel = bankRow(page, "Esselunga");
  await essel.getByRole("button", { name: "Shared" }).click();
  await expect(essel.getByTestId("result-line")).toHaveText("Shared · Esselunga · General · 50/50");
  await essel.getByRole("button", { name: "Undo" }).click();
  await expect(essel.getByRole("button", { name: "Shared" })).toBeVisible();
  await snap(page, testInfo);
  await page.getByRole("link", { name: "Back to expenses" }).click();
  await expect(page.getByText("No expenses yet.")).toBeVisible();
  await expect(page.getByTestId("to-review")).toHaveText("3 to review");
});

test("test_remembered_shop_prefills_the_next_upload", async ({ page }, testInfo) => {
  await openImport(page);
  await reviewThree(page);
  await uploadBank(page, fixture("revolut_review_next.csv"));
  await expect(page.getByTestId("upload-result")).toHaveText("1 new to review, 0 already imported");
  const next = bankRow(page, "ESSELUNGA MILANO");
  await expect(next.locator("select option:checked")).toHaveText("Groceries");
  await expect(next.getByTestId("split-label")).toHaveText("50/50");
  await snap(page, testInfo);
  await next.getByRole("button", { name: "Shared" }).click();
  await expect(next.getByTestId("result-line")).toHaveText("Shared · Esselunga · Groceries · 50/50");
});

const snap030 = (page: Page, info: TestInfo, suffix = "") => shot(page, info, "030", suffix);

test("test_second_upload_prefills_from_history", async ({ page }, testInfo) => {
  await openImport(page, "merchant_first.csv");
  const first = bankRow(page, "ESSELUNGA SPA 4417 MILANO");
  await expect(first.getByTestId("history-hint")).toHaveCount(0);
  await first.getByLabel("Description for ESSELUNGA SPA 4417 MILANO").fill("Mercado");
  await first.getByLabel("Category for ESSELUNGA SPA 4417 MILANO").selectOption({ label: "Groceries" });
  await expect(first.getByTestId("split-label")).toHaveText("50/50");
  await snap030(page, testInfo, "-first-upload");
  await first.getByRole("button", { name: "Shared" }).click();
  await expect(first.getByTestId("result-line")).toHaveText("Shared · Mercado · Groceries · 50/50");

  await uploadBank(page, fixture("merchant_second.csv"));
  await expect(page.getByTestId("upload-result")).toHaveText("1 new to review, 0 already imported");
  const second = bankRow(page, "Esselunga S.p.A. 0921");
  await expect(second.getByLabel("Description for Esselunga S.p.A. 0921")).toHaveValue("Mercado");
  await expect(second.getByTestId("bank-text")).toHaveText("Esselunga S.p.A. 0921");
  await expect(second.locator("select option:checked")).toHaveText("Groceries");
  await expect(second.getByTestId("split-label")).toHaveText("50/50");
  await expect(second.getByTestId("history-hint")).toHaveText("· from history · used 1×");
  await expectNoHorizontalScroll(page);
  await snap030(page, testInfo, "-second-upload");
  await second.getByRole("button", { name: "Shared" }).click();
  await expect(second.getByTestId("result-line")).toHaveText("Shared · Mercado · Groceries · 50/50");
});

/** First upload decided as "Mercado / Groceries / 50/50", then back on the expense list. */
async function learnMercado(page: Page) {
  await openImport(page, "merchant_first.csv");
  const first = bankRow(page, "ESSELUNGA SPA 4417 MILANO");
  await first.getByLabel("Description for ESSELUNGA SPA 4417 MILANO").fill("Mercado");
  await first.getByLabel("Category for ESSELUNGA SPA 4417 MILANO").selectOption({ label: "Groceries" });
  await first.getByRole("button", { name: "Shared" }).click();
  await expect(first.getByTestId("result-line")).toHaveText("Shared · Mercado · Groceries · 50/50");
}

test("test_typing_known_merchant_preselects_category", async ({ page }, testInfo) => {
  await learnMercado(page);
  await page.getByRole("link", { name: "Back to expenses" }).click();
  // A newer expense in another category, so the sheet does not open on Groceries already.
  await page.getByLabel("Add expense").click();
  await page.getByLabel(/Amount/).fill("20");
  await page.getByLabel("Description").fill("Pizza");
  await page.getByRole("button", { name: /›/ }).click();
  await page.getByRole("tab", { name: "Food and drink" }).click();
  await page.getByRole("option", { name: "Dining out" }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("expense-row").filter({ hasText: "Pizza" })).toContainText("Dining out");

  await page.getByLabel("Add expense").click();
  const category = page.getByRole("button", { name: /›/ });
  await expect(category).toHaveText("Food and drink › Dining out");
  await page.getByLabel(/Amount/).fill("12");
  await page.getByLabel("Description").fill("Esselunga S.p.A.");
  await expect(page.getByTestId("from-last-time")).toContainText("Category and split from last time.");
  await expect(category).toHaveText("Food and drink › Groceries");
  await snap030(page, testInfo);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("expense-row").filter({ hasText: "Esselunga S.p.A." })).toContainText("Groceries");
});

test("test_learned_shop_can_be_forgotten_and_made_a_rule", async ({ page }, testInfo) => {
  await learnMercado(page);
  await page.goto(`/g/${HOME}/settings`);
  const shop = page.getByTestId("learned-shop");
  await expect(shop).toHaveCount(1);
  await expect(shop).toContainText("Mercado → Groceries");
  await expect(shop).toContainText("esselunga · used 1×");
  await shop.scrollIntoViewIfNeeded();
  await snap030(page, testInfo, "-learned");
  await shop.getByRole("button", { name: "Make it a rule" }).click();
  await expect(page.getByTestId("shop-rule")).toContainText("esselunga → Groceries · 50/50");
  await shop.getByRole("button", { name: "Forget" }).click();
  await page.getByRole("button", { name: "Forget it" }).click();
  await expect(page.getByTestId("learned-shop")).toHaveCount(0);
});

// ---- 060: no built-in banks; the import page offers only MY formats (KEY, e2e half) ----

test("test_no_formats_import_page_shows_only_the_empty_state", async ({ page }, testInfo) => {
  resetFixture(); // no --with-bank-formats: Alice has no format at all
  const uploads: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().includes("/bank-imports/")) uploads.push(r.url());
  });
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  const empty = page.getByTestId("no-bank-formats");
  await expect(empty).toContainText("No bank formats yet.");
  await expect(empty.getByRole("link", { name: "Create one in Settings › Bank formats" })).toHaveAttribute("href", /\/settings\/bank-formats\/new\?from=/);
  // No format, no file control, no Import: a Wise or Revolut file cannot be uploaded at all.
  await expect(page.getByLabel("Bank file", { exact: true })).toHaveCount(0);
  await expect(page.getByTestId("bank-import-file")).toHaveCount(0);
  await expect(page.getByText(/Revolut or Wise/)).toHaveCount(0);
  expect(uploads).toEqual([]);
  await shot(page, testInfo, "060", "-empty-phone-light");
});

test("test_import_page_lists_only_my_own_formats", async ({ page }) => {
  // --with-bank-formats: Alice has Revolut and Wise; Bea has her own Wise in the same Home.
  await loginAs(page, "b@example.com");
  await page.goto(`/g/${HOME}/bank-import`);
  await expect(page.getByRole("combobox", { name: "Bank format" }).locator("option")).toHaveText(["Wise"]);
  await page.goto("/settings/bank-formats");
  await expect(page.getByTestId("format-row")).toHaveCount(1);
});
