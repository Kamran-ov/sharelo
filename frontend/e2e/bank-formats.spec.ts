import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

// Ticket 042: an unknown bank's CSV opens the wizard; later files are recognised.
test.beforeEach(() => resetFixture());

const snap = (page: Page, info: TestInfo, suffix = "") => shot(page, info, "042", suffix);
const fixture = (name: string) => path.resolve(process.cwd(), "e2e/fixtures", name);
const fileInput = (page: Page) => page.getByLabel(/Revolut or Wise statement/);

async function openImport(page: Page) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await expect(page.getByTestId("from-date")).toBeVisible();
}

async function mapIntesa(page: Page, { decimal = ",", thousands = "." } = {}) {
  const wizard = page.getByTestId("bank-format-wizard");
  await expect(wizard.getByTestId("format-name")).toBeVisible();
  await wizard.getByTestId("format-name").fill("Intesa Sanpaolo");
  await wizard.getByRole("button", { name: "Next" }).click();
  // The guesses are already there: a confirmation, not a form to fill.
  await expect(wizard.getByTestId("map-date")).toHaveValue("Data contabile");
  await expect(wizard.getByTestId("map-debit")).toHaveValue("Dare");
  await wizard.getByTestId("map-decimal").selectOption(decimal);
  await wizard.getByTestId("map-thousands").selectOption(thousands);
  await wizard.getByTestId("to-preview").click();
  return wizard;
}

test("test_unknown_file_opens_the_wizard_and_lands_in_the_review_list", async ({ page }, testInfo) => {
  await openImport(page);
  await fileInput(page).setInputFiles(fixture("intesa_oct.csv"));
  const wizard = page.getByTestId("bank-format-wizard");
  await expect(wizard).toContainText("We don’t know this bank yet");
  await expect(wizard).toContainText("Found 6 columns on line 4");
  await snap(page, testInfo, "-1-name");

  // A wrong decimal separator: every amount is red and Save stays off.
  await mapIntesa(page, { decimal: ".", thousands: "" });
  await expect(wizard.getByTestId("cell-error").first()).toContainText("not an amount in this format");
  await expect(wizard.getByTestId("save-format")).toBeDisabled();
  await expectNoHorizontalScroll(page);
  await snap(page, testInfo, "-2-errors");

  // Fixing the mapping enables Save.
  await wizard.getByRole("button", { name: "Back" }).click();
  await wizard.getByTestId("map-decimal").selectOption(",");
  await wizard.getByTestId("map-thousands").selectOption(".");
  await wizard.getByTestId("to-preview").click();
  await expect(wizard.getByTestId("preview-summary")).toHaveText("5 payments out · 2,132.26 EUR · 2 other lines skipped");
  await expect(wizard.getByTestId("cell-error")).toHaveCount(0);
  await expect(wizard.getByTestId("save-format")).toBeEnabled();
  await snap(page, testInfo, "-3-clean");

  await wizard.getByTestId("save-format").click();
  await expect(wizard).toHaveCount(0);
  await expect(page.getByTestId("upload-result")).toHaveText("5 new, 0 already imported, 2 not money out");
  await expect(page.getByTestId("bank-row")).toHaveCount(5);
  await expect(page.getByTestId("bank-row").filter({ hasText: "BAR CENTRALE" })).toHaveCount(2);
  await expectNoHorizontalScroll(page);
  await snap(page, testInfo, "-4-review");
});

test("test_second_upload_with_reordered_columns_goes_straight_to_review", async ({ page }, testInfo) => {
  await openImport(page);
  await fileInput(page).setInputFiles(fixture("intesa_oct.csv"));
  await (await mapIntesa(page)).getByTestId("save-format").click();
  await expect(page.getByTestId("upload-result")).toHaveText("5 new, 0 already imported, 2 not money out");

  await fileInput(page).setInputFiles(fixture("intesa_nov_reordered.csv"));
  await expect(page.getByTestId("upload-result")).toHaveText("2 new, 0 already imported, 1 not money out");
  await expect(page.getByTestId("bank-format-wizard")).toHaveCount(0);
  await expect(page.getByTestId("read-as")).toHaveText("Read as Intesa Sanpaolo · change");
  await expect(page.getByTestId("bank-row").filter({ hasText: "COOP FIRENZE" })).toHaveCount(1);
  await page.evaluate(() => window.scrollTo(0, 0));
  await snap(page, testInfo);
});

test("test_renamed_header_names_the_column_and_edit_format_fixes_it", async ({ page }, testInfo) => {
  await openImport(page);
  await fileInput(page).setInputFiles(fixture("intesa_oct.csv"));
  await (await mapIntesa(page)).getByTestId("save-format").click();
  await expect(page.getByTestId("upload-result")).toBeVisible();

  await fileInput(page).setInputFiles(fixture("intesa_dec_renamed.csv"));
  await expect(page.getByTestId("upload-error")).toHaveText('Intesa Sanpaolo: the file has no column "Dare"');
  await page.evaluate(() => window.scrollTo(0, 0));
  await snap(page, testInfo, "-refused");

  await page.getByTestId("edit-format").click();
  const wizard = page.getByTestId("bank-format-wizard");
  await expect(wizard.getByTestId("map-debit")).toHaveValue("");
  await wizard.getByTestId("map-debit").selectOption("Addebito");
  await wizard.getByTestId("to-preview").click();
  await expect(wizard.getByTestId("preview-summary")).toHaveText("1 payment out · 4.80 EUR · 1 other line skipped");
  await snap(page, testInfo, "-edit");
  await wizard.getByTestId("save-format").click();
  await expect(wizard).toHaveCount(0);
  await expect(page.getByTestId("upload-result")).toHaveText("1 new, 0 already imported, 1 not money out");
  await expect(page.getByTestId("bank-row").filter({ hasText: "PANIFICIO ROSSI" })).toHaveCount(1);
});

test("test_settings_lists_renames_and_deletes_a_bank_format", async ({ page }, testInfo) => {
  await openImport(page);
  await fileInput(page).setInputFiles(fixture("intesa_oct.csv"));
  await (await mapIntesa(page)).getByTestId("save-format").click();
  await expect(page.getByTestId("upload-result")).toBeVisible();

  await page.goto(`/g/${HOME}/settings`);
  const row = page.getByTestId("bank-format");
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("Intesa Sanpaolo");
  await row.getByRole("button", { name: "Rename" }).click();
  await row.getByTestId("rename-format").fill("Intesa");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row.locator(".font-medium")).toHaveText("Intesa");
  await row.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await expectNoHorizontalScroll(page);
  await snap(page, testInfo);

  await row.getByRole("button", { name: "Delete" }).click();
  await page.getByTestId("confirm-delete-format").click();
  await expect(page.getByTestId("bank-format")).toHaveCount(0);

  // Deleted: the same bank opens the wizard again.
  await page.goto(`/g/${HOME}/bank-import`);
  await fileInput(page).setInputFiles(fixture("intesa_nov_reordered.csv"));
  await expect(page.getByTestId("bank-format-wizard")).toContainText("We don’t know this bank yet");
});
