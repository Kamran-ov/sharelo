import type { Page } from "@playwright/test";

import { revolut, shootBoth } from "./bankPolish";
import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 064 on desktop (1440×900): choices are saved, and disagreeing Remembers are settled.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture("--with-bank-formats"));

const review = (page: Page) => page.getByRole("table", { name: "Bank rows to review" });
const rowOf = (page: Page, shop: string) => review(page).locator("tbody tr[data-row]").filter({ hasText: shop });
const status = (page: Page) => page.getByTestId("draft-status");

async function upload(page: Page, shops: string[]) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, revolut("drafts.csv", shops));
  await expect(review(page).locator("tbody tr[data-row]")).toHaveCount(shops.length);
}

async function editText(page: Page, shop: string, column: string, value: string) {
  await rowOf(page, shop).getByRole("button", { name: `Edit ${column} of ${shop}` }).dblclick();
  const box = rowOf(page, shop).getByRole(column === "Category" ? "combobox" : "textbox", { name: `${column} of ${shop}` });
  await box.fill(value);
  if (column === "Category") await rowOf(page, shop).getByRole("option", { name: /Dining out/ }).click();
  else await box.press("Enter");
}

async function expectEdits(page: Page) {
  await expect(rowOf(page, "Alpha")).toContainText("Dining out");
  await expect(rowOf(page, "Beta")).toContainText("A present");
  await expect(page.getByRole("combobox", { name: "Split for Gamma" })).toHaveValue("personal");
  await expect(rowOf(page, "Delta")).not.toContainText("Dining out");
}

test("test_three_edits_survive_reload_and_a_second_browser", async ({ page, browser, baseURL }) => {
  // KEY 1 (064): red when the page ignores the saved draft.
  await upload(page, ["Alpha", "Beta", "Gamma", "Delta"]);
  await editText(page, "Alpha", "Category", "Dining");
  await editText(page, "Beta", "Description", "A present");
  await page.getByRole("combobox", { name: "Split for Gamma" }).selectOption("personal");
  await expect(status(page)).toHaveText("Saved");
  await shootBoth(page, "review-saved", "desktop");

  await page.reload();
  await expectEdits(page);

  const other = await browser.newContext({ baseURL, viewport: { width: 1440, height: 900 } });
  const second = await other.newPage();
  await loginAsFixtureUser(second);
  await second.goto(`/g/${HOME}/bank-import`);
  await expectEdits(second);
  await other.close();
});

test("test_failed_save_is_shown_and_retry_saves", async ({ page }) => {
  await upload(page, ["Alpha", "Beta"]);
  await page.route("**/bank-rows/drafts", (route) => route.abort());
  await editText(page, "Beta", "Description", "A present");
  await expect(status(page)).toContainText("Not saved: Cannot reach the server");
  await shootBoth(page, "review-save-failed", "desktop");
  await page.unroute("**/bank-rows/drafts");
  await status(page).getByRole("button", { name: "Retry" }).click();
  await expect(status(page)).toHaveText("Saved");
  await page.reload();
  await expect(rowOf(page, "Beta")).toContainText("A present");
});

test("test_disagreeing_remember_rows_are_settled_before_import", async ({ page }) => {
  await upload(page, ["Coop 11", "Coop 22", "Alpha"]);
  await page.getByRole("checkbox", { name: "Remember Coop 11" }).check();
  await page.getByRole("checkbox", { name: "Remember Coop 22" }).check();
  await page.getByRole("combobox", { name: "Split for Coop 22" }).selectOption("personal");
  await page.getByTestId("import-chosen").click();
  const dialog = page.getByRole("alertdialog", { name: "Which one should be remembered?" });
  await expect(dialog.getByRole("button", { name: "Import 3" })).toBeDisabled();
  await shootBoth(page, "remember-conflict", "desktop");
  await dialog.getByRole("radio", { name: /^Personal/ }).check();
  await dialog.getByRole("button", { name: "Import 3" }).click();
  await expect(page.getByTestId("import-result")).toContainText("3 added");
  await page.goto(`/g/${HOME}/settings?section=shop-rules`);
  const rules = page.getByRole("table", { name: "Shop rules" });
  await expect(rules.locator("tbody tr[data-row]")).toHaveCount(1);
  await expect(rules).toContainText("Coop 22");
});
