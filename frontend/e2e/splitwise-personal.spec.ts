// Ticket 045: a full Splitwise export, its three rows someone paid for themselves (every person
// 0.00), asked per row / assigned all / skipped, or matched by description markers.
import { readFileSync } from "node:fs";
import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

test.beforeEach(() => resetFixture());

const snap = (page: Page, info: TestInfo, suffix = "") => shot(page, info, "045", suffix);
// The fixture's people are Sam and Alex; Sam becomes the World's Alice (a member), Alex is new.
const FULL = readFileSync(path.resolve(process.cwd(), "e2e/fixtures", "splitwise_full_export.csv"), "utf8").replace(/Sam/g, "Alice");
const FILE = { name: "full.csv", mimeType: "text/csv", buffer: Buffer.from(FULL) };

async function uploadAndMatch(page: Page) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByText("No expenses yet.")).toBeVisible();
  await page.getByTestId("empty-splitwise-import").click();
  await expect(page.getByTestId("splitwise-api-hint")).toContainText("keeps who paid for every row");
  await page.getByTestId("splitwise-file").setInputFiles(FILE);
  await expect(page.getByTestId("splitwise-summary")).toContainText("70 rows, 2026-02-03 to 2026-04-21 · EUR · 2 people");
  await page.getByRole("button", { name: "Match people" }).click();
  await expect(page.getByLabel("Match Alice").locator("option:checked")).toHaveText("Alice");
  await page.getByLabel("Match Alex").selectOption("new");
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByTestId("splitwise-advanced")).toBeVisible();
}

test("test_default_asks_then_skip_these_rows_imports_66_and_1", async ({ page }, testInfo) => {
  await uploadAndMatch(page);
  await expect(page.getByTestId("splitwise-markers-on")).not.toBeChecked();
  await page.getByRole("button", { name: "Preview" }).click();
  const section = page.getByTestId("splitwise-personal");
  await expect(section).toContainText("3 expenses someone paid for themselves — Splitwise's export doesn't say who");
  await expect(section.getByRole("listitem")).toHaveCount(3);
  await expect(page.getByTestId("splitwise-counts")).toContainText("66 new expenses, 1 new payment");
  await expect(page.getByTestId("splitwise-personal-counts")).toContainText("3 still to decide");
  await expect(page.getByRole("button", { name: "Import" })).toBeDisabled();
  await expectNoHorizontalScroll(page);
  await section.scrollIntoViewIfNeeded();
  await snap(page, testInfo, "-1-preview-personal");

  await page.getByRole("button", { name: "Skip these rows" }).click();
  await expect(page.getByTestId("splitwise-personal-counts")).toContainText("3 skipped · 0 still to decide");
  await expect(page.getByRole("button", { name: "Import" })).toBeEnabled();
  await page.getByRole("button", { name: "Import" }).click();
  await expect(page.getByTestId("splitwise-result")).toContainText("Imported 66 expenses and 1 payment; 3 skipped");
});

test("test_markers_assign_three_rows_and_store_them_without_the_marker", async ({ page }, testInfo) => {
  await uploadAndMatch(page);
  await page.getByTestId("splitwise-markers-on").check();
  await expect(page.getByLabel("Marker for Alice")).toHaveValue("");
  await expect(page.getByLabel("Marker for Alex")).toHaveValue("");
  await page.getByLabel("Marker for Alice").fill("Alice-");
  await page.getByLabel("Marker for Alex").fill("alex-");
  await expect(page.getByTestId("splitwise-marker-count")).toHaveText("Markers matched 3 of 3 personal rows");
  await expectNoHorizontalScroll(page);
  await page.getByTestId("splitwise-advanced").scrollIntoViewIfNeeded();
  await snap(page, testInfo, "-1-advanced-markers");

  await page.getByRole("button", { name: "Preview" }).click();
  const section = page.getByTestId("splitwise-personal");
  await expect(section.getByText("By marker")).toHaveCount(3);
  await expect(page.getByTestId("splitwise-personal-50")).toContainText("coffee");
  await expect(page.getByLabel("Who paid Alex- coffee")).toHaveValue("Alex");
  await expect(page.getByLabel("Who paid Alice- flight x-y")).toHaveValue("Alice");
  await expect(page.getByTestId("splitwise-balances").getByRole("row", { name: /Alice/ })).toContainText("✓ Equal");
  await expect(page.getByRole("button", { name: "Import" })).toBeEnabled();
  await section.scrollIntoViewIfNeeded();
  await snap(page, testInfo, "-2-preview-personal");

  await page.getByRole("button", { name: "Import" }).click();
  await expect(page.getByTestId("splitwise-result")).toContainText("Imported 66 expenses, 1 payment and 3 personal expenses; 0 skipped");
  await snap(page, testInfo, "-3-result");

  // "pottery" is unique in the file (several shared rows are called "Coffee").
  await page.goto(`/g/${HOME}/expenses?q=pottery`);
  const rows = page.getByTestId("expense-row");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("pottery");
  await expect(rows.first()).not.toContainText("Alex-");
});

test("test_choose_by_hand_and_assign_all_enable_import", async ({ page }) => {
  await uploadAndMatch(page);
  await page.getByRole("button", { name: "Preview" }).click();
  await page.getByLabel("Who paid Alice- flight x-y").selectOption("Alex");
  await expect(page.getByTestId("splitwise-personal-counts")).toContainText("1 chosen by hand");
  await expect(page.getByRole("button", { name: "Import" })).toBeDisabled();
  await page.getByLabel("Assign all to").selectOption("Alice");
  await page.getByRole("button", { name: "Assign all" }).click();
  await expect(page.getByTestId("splitwise-personal-counts")).toContainText("3 chosen by hand");
  await expect(page.getByLabel("Who paid Alice- flight x-y")).toHaveValue("Alice");
  await page.getByRole("button", { name: "Import" }).click();
  await expect(page.getByTestId("splitwise-result")).toContainText("Imported 66 expenses, 1 payment and 3 personal expenses; 0 skipped");
});
