import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, shot, uploadBank } from "./helpers";

// Ticket 060 on the phone: a bank format is made in Settings from a sample file (no built-in
// banks), the group import uses one of MY formats and always ends in review.
test.beforeEach(() => resetFixture("--with-bank-formats"));

const fixture = (name: string) => path.resolve(process.cwd(), "e2e/fixtures", name);

async function both(page: Page, info: TestInfo, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shot(page, info, "060", `-${name}-phone-${mode}`);
  }
  await page.emulateMedia({ colorScheme: "light" });
}

test("test_create_wise_format_then_import_reviews_only_completed_money_out", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.goto("/settings");
  await page.getByTestId("settings-bank-formats-link").click();
  await expect(page.getByTestId("format-row")).toHaveCount(2); // the seeded Revolut and Wise
  await both(page, testInfo, "list");

  await page.getByTestId("create-format").click();
  await expect(page).toHaveURL(/\/settings\/bank-formats\/new$/);
  await page.getByTestId("format-name").fill("Wise EUR");
  await page.getByLabel("Sample file").setInputFiles(fixture("wise_2026_12.csv"));
  await both(page, testInfo, "create-upload");

  // Guessed from the sample: direction mode, OUT = out, IN = in, status keep COMPLETED.
  await expect(page.getByTestId("amount-mode-direction")).toBeChecked();
  const directions = page.getByTestId("direction-values");
  await expect(directions.getByTestId("direction-OUT-out")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("status-COMPLETED")).toHaveAttribute("aria-pressed", "true");
  // NEUTRAL has no choice yet: its lines are errors and Save stays off.
  await expect(page.getByTestId("cell-error").first()).toContainText("not chosen");
  await expect(page.getByTestId("save-format")).toBeDisabled();
  await directions.getByTestId("direction-NEUTRAL-skip").click();
  await expect(page.getByTestId("preview-summary")).toHaveText(
    "10 payments out · 2,118.15 EUR + 63.20 GBP · skipped: 2 NEUTRAL · 3 money in · 2 status CANCELLED · 1 status REFUNDED",
  );
  await expect(page.getByTestId("preview-row").first()).toContainText("Category: Groceries");
  await expectNoHorizontalScroll(page);
  await directions.scrollIntoViewIfNeeded();
  await both(page, testInfo, "create-direction");
  await page.getByTestId("preview-summary").scrollIntoViewIfNeeded();
  await both(page, testInfo, "create-preview");
  await page.getByTestId("save-format").click();
  await expect(page).toHaveURL(/\/settings\/bank-formats$/);
  await expect(page.getByTestId("format-row").filter({ hasText: "Wise EUR" })).toContainText("CSV · 21 columns · last used never · not used yet");

  // Import in the group: only my formats, then review. Nothing is an expense yet.
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, fixture("wise_2026_12.csv"), "Wise EUR");
  await expect(page.getByTestId("upload-result")).toHaveText(
    "10 new to review, 0 already imported, skipped: 2 NEUTRAL · 3 money in · 2 status CANCELLED · 1 status REFUNDED",
  );
  await expect(page.getByTestId("bank-row")).toHaveCount(10);
  const tesco = page.getByTestId("bank-row").filter({ hasText: "Tesco" });
  await expect(tesco.getByTestId("row-hints")).toHaveText("Category: Groceries");
  await expect(tesco.locator("select option:checked")).toHaveText("Groceries"); // the hint names a default category
  await tesco.scrollIntoViewIfNeeded();
  await both(page, testInfo, "review-hints");
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByText("No expenses yet.")).toBeVisible();
});

test("test_missing_column_offers_edit_format_with_this_file_then_imports", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, fixture("revolut_review_nofee.csv"), "Revolut");
  const mismatch = page.getByTestId("format-mismatch");
  await expect(mismatch).toContainText("This file doesn’t match Revolut.");
  await expect(mismatch).toContainText("Missing columns: Fee");
  await expect(page.getByTestId("bank-row")).toHaveCount(0);
  await expectNoHorizontalScroll(page);
  await both(page, testInfo, "mismatch");

  await page.getByRole("button", { name: "Edit format with this file" }).click();
  const editor = page.getByTestId("bank-format-editor");
  await expect(editor.getByTestId("diff-missing")).toHaveText("Missing compared to the saved format: Fee");
  await expect(editor.getByTestId("preview-summary")).toContainText("3 payments out");
  await editor.getByTestId("save-format").click();
  // Saved, then the same file uploaded again with the edited format.
  await expect(page.getByTestId("upload-result")).toHaveText("3 new to review, 0 already imported");
  await expect(page.getByTestId("bank-row")).toHaveCount(3);
});

test("test_delete_format_asks_and_keeps_imported_rows", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, fixture("revolut_review.csv"));
  await expect(page.getByTestId("bank-row")).toHaveCount(3);
  await page.goto("/settings/bank-formats");
  const revolut = page.getByTestId("format-row").filter({ hasText: "Revolut" });
  await expect(revolut).toContainText("used in 1 import");
  await revolut.getByRole("button", { name: "Delete Revolut" }).click();
  await expect(page.getByTestId("confirm-delete-format")).toContainText("Rows you already imported with it stay");
  await page.getByTestId("confirm-delete-format").getByRole("button", { name: "Delete" }).click();
  await expect(page.getByTestId("format-row")).toHaveCount(1);
  await page.goto(`/g/${HOME}/bank-import`);
  await expect(page.getByTestId("bank-row")).toHaveCount(3);
  await expect(page.getByRole("combobox", { name: "Bank format" }).locator("option")).toHaveText(["Wise"]);
});
