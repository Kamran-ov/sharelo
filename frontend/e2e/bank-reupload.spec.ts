import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

// Ticket 041: start date, byte-identical re-upload, "maybe imported before".
test.beforeEach(() => resetFixture());

const snap = (page: Page, info: TestInfo, suffix = "") => shot(page, info, "041", suffix);
const fixture = (name: string) => path.resolve(process.cwd(), "e2e/fixtures", name);
const fileInput = (page: Page) => page.getByLabel(/Revolut or Wise statement/);

async function openImport(page: Page) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await expect(page.getByTestId("from-date")).toBeVisible();
}

test("test_start_date_leaves_older_rows_out", async ({ page }, testInfo) => {
  await openImport(page);
  await page.getByTestId("from-date").fill("2026-10-03");
  await fileInput(page).setInputFiles(fixture("revolut_review.csv"));
  await expect(page.getByTestId("upload-result")).toHaveText("2 new, 0 already imported, 0 not money out, 1 before the start date");
  await expect(page.getByTestId("bank-row")).toHaveCount(2);
  await expect(page.getByTestId("bank-row").filter({ hasText: "Esselunga" })).toHaveCount(0);
  await expectNoHorizontalScroll(page);
  await snap(page, testInfo);
});

test("test_same_file_again_is_refused_and_edited_export_is_flagged", async ({ page }, testInfo) => {
  await openImport(page);
  await fileInput(page).setInputFiles(fixture("revolut_review.csv"));
  await expect(page.getByTestId("upload-result")).toHaveText("3 new, 0 already imported, 0 not money out");

  // The bank renamed the shop between two exports: a new id, so a new row, flagged.
  await fileInput(page).setInputFiles(fixture("revolut_review_edited.csv"));
  await expect(page.getByTestId("upload-result")).toHaveText("1 new, 2 already imported, 0 not money out");
  const edited = page.getByTestId("bank-row").filter({ hasText: "ESSELUNGA SPA" });
  await expect(edited.getByTestId("possibly-reimported")).toContainText("Maybe imported before: Esselunga · 2 Oct from your");
  await expect(page.getByTestId("chip-possibly_added")).toContainText("1");
  await expectNoHorizontalScroll(page);
  await edited.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await snap(page, testInfo, "-flagged");

  await edited.getByRole("button", { name: "Skip" }).click();
  await expect(edited.getByTestId("result-line")).toHaveText("Skipped");

  // The very same bytes again: refused in words, nothing staged.
  await fileInput(page).setInputFiles(fixture("revolut_review.csv"));
  const refused = page.getByRole("alert").filter({ hasText: "already uploaded" });
  await expect(refused).toHaveText(/^This file was already uploaded on \d{1,2} [A-Z][a-z]{2}( \d{4})?$/);
  await page.evaluate(() => window.scrollTo(0, 0));
  await snap(page, testInfo, "-refused");
});

test("test_add_anyway_on_an_imported_before_row_shows_the_normal_buttons", async ({ page }) => {
  await openImport(page);
  await fileInput(page).setInputFiles(fixture("revolut_review.csv"));
  await expect(page.getByTestId("upload-result")).toBeVisible();
  await fileInput(page).setInputFiles(fixture("revolut_review_edited.csv"));
  await expect(page.getByTestId("upload-result")).toHaveText("1 new, 2 already imported, 0 not money out");
  const edited = page.getByTestId("bank-row").filter({ hasText: "ESSELUNGA SPA" });
  await edited.getByRole("button", { name: "Add anyway" }).click();
  await expect(edited.getByTestId("possibly-reimported")).toHaveCount(0);
  await edited.getByRole("button", { name: "Personal" }).click();
  await expect(edited.getByTestId("result-line")).toContainText("Personal · ESSELUNGA SPA");
});
