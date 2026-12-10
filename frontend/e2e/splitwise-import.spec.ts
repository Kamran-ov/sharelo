import { readFileSync } from "node:fs";
import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

test.beforeEach(() => resetFixture());

const snap = (page: Page, info: TestInfo, suffix = "") => shot(page, info, "035", suffix);
/** Brings the balance table to the top of the phone viewport for the screenshot. */
const toTop = (page: Page) => page.getByTestId("splitwise-balances").evaluate((el) => el.scrollIntoView({ block: "start" }));
const FILE = path.resolve(process.cwd(), "e2e/fixtures", "splitwise_home.csv");

async function openFromEmptyGroup(page: Page) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByText("No expenses yet.")).toBeVisible();
  await page.getByTestId("empty-splitwise-import").click();
  await expect(page).toHaveURL(new RegExp(`/import\\?source=splitwise-csv&group=${HOME}$`)); // 058
}

async function upload(page: Page, file: string | { name: string; mimeType: string; buffer: Buffer } = FILE) {
  await page.getByTestId("splitwise-file").setInputFiles(file);
  await expect(page.getByTestId("splitwise-summary")).toContainText("6 rows, 2026-01-03 to 2026-01-15 · EUR · 2 people");
}

async function matchAndPreview(page: Page) {
  await page.getByRole("button", { name: "Match people" }).click();
  await expect(page.getByLabel("Match Alice")).toHaveValue(/\d+/);
  await expect(page.getByLabel("Match Alice").locator("option:checked")).toHaveText("Alice");
  await expect(page.getByLabel("Match Sam")).toHaveValue("");
  await expect(page.getByRole("button", { name: "Next" })).toBeDisabled();
  await page.getByLabel("Match Sam").selectOption("new");
  await toPreviewSkippingHaircut(page);
}

/** Next → (Advanced, left off) → Preview, then Skip the one row someone paid for themselves (045). */
async function toPreviewSkippingHaircut(page: Page) {
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByTestId("splitwise-markers-on")).not.toBeChecked();
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByTestId("splitwise-preview")).toBeVisible();
  await page.getByLabel("Who paid Haircut").selectOption("skip");
  await expect(page.getByLabel("Who paid Haircut")).toHaveValue("skip");
}

test("test_upload_match_preview_import_then_list", async ({ page }, testInfo) => {
  await openFromEmptyGroup(page);
  await upload(page);
  await snap(page, testInfo, "-1-summary");
  await matchAndPreview(page);
  await expect(page.getByTestId("splitwise-counts")).toContainText("4 new expenses, 1 new payment · 0 already imported · 1 skipped");
  const table = page.getByTestId("splitwise-balances");
  await expect(table.getByRole("row", { name: /Alice/ })).toContainText("−356.25 EUR");
  await expect(table.getByRole("row", { name: /Alice/ })).toContainText("✓ Equal");
  await expect(table.getByRole("row", { name: /Sam/ })).toContainText("+356.25 EUR");
  await expect(table.getByRole("row", { name: /Sam/ })).toContainText("✓ Equal");
  await expect(page.getByRole("button", { name: "Import" })).toBeEnabled();
  await expectNoHorizontalScroll(page);
  await toTop(page);
  await snap(page, testInfo, "-2-preview");

  await page.getByRole("button", { name: "Import" }).click();
  await expect(page.getByTestId("splitwise-result")).toContainText("Imported 4 expenses and 1 payment; 1 skipped");
  await expect(page.getByTestId("splitwise-result")).toContainText("Added: Sam");
  await snap(page, testInfo, "-3-result");

  await page.getByRole("link", { name: "See expenses" }).click();
  const rows = page.getByTestId("expense-row");
  await expect(rows).toHaveCount(4);
  await expect(rows.filter({ hasText: "Rent" })).toContainText("1,200.00");
  await snap(page, testInfo, "-4-list");
});

test("test_reupload_shows_nothing_new_and_import_disabled", async ({ page }, testInfo) => {
  await openFromEmptyGroup(page);
  await upload(page);
  await matchAndPreview(page);
  await page.getByRole("button", { name: "Import" }).click();
  await expect(page.getByTestId("splitwise-result")).toBeVisible();

  // 058: the old group URL lands on the app-level Import page with this group chosen.
  await page.goto(`/g/${HOME}/splitwise-import`);
  await expect(page).toHaveURL(new RegExp(`/import\\?source=splitwise-csv&group=${HOME}$`));
  await upload(page);
  await page.getByRole("button", { name: "Match people" }).click();
  await expect(page.getByLabel("Match Sam").locator("option:checked")).toHaveText("Sam");
  await toPreviewSkippingHaircut(page);
  await expect(page.getByTestId("splitwise-nothing-new")).toHaveText("0 new rows: nothing new in this file.");
  await expect(page.getByTestId("splitwise-counts")).toContainText("5 already imported");
  await expect(page.getByRole("button", { name: "Import" })).toBeDisabled();
  await toTop(page);
  await snap(page, testInfo);
});

test("test_edited_total_names_the_person_and_disables_import", async ({ page }, testInfo) => {
  await openFromEmptyGroup(page);
  const edited = readFileSync(FILE, "utf8").replace("-356.25,356.25", "-356.26,356.26");
  await upload(page, { name: "edited.csv", mimeType: "text/csv", buffer: Buffer.from(edited) });
  await matchAndPreview(page);
  await expect(page.getByTestId("splitwise-refusal")).toContainText("does not add up to its own Total balance row");
  await expect(page.getByTestId("splitwise-refusal")).toContainText("Alice");
  await expect(page.getByTestId("splitwise-balances").getByRole("row", { name: /Alice/ })).toContainText("✗ Differs");
  await expect(page.getByRole("button", { name: "Import" })).toBeDisabled();
  await toTop(page);
  await snap(page, testInfo);
});
