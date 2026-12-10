import path from "node:path";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture, shot, uploadBank } from "./helpers";

// Ticket 058 (desktop, 1440×900): Import in the sidebar under Home, above the groups; two
// Splitwise groups imported in one run from the new page (the 046 fake: Casa 7100, Lisbon 7200).
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

test("test_desktop_import_from_sidebar_two_groups_in_one_run", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.getByTestId("sidebar-import").click();
  await expect(page).toHaveURL(/\/import$/);
  await page.getByTestId("import-source-splitwise-api").click();
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shot(page, testInfo, "058", `-desktop-${mode}`);
  }
  await page.emulateMedia({ colorScheme: "light" });
  await page.getByTestId("sw-key").fill("e2e-good");
  await page.getByTestId("sw-fetch").click();
  await page.getByTestId("sw-tick-7100").check();
  await page.getByTestId("sw-target-existing-7100").check();
  await page.getByTestId("sw-existing-7100").selectOption(String(HOME));
  await page.getByTestId("sw-tick-7200").check();
  await page.getByTestId("sw-start").click();
  await page.getByTestId("sw-preview").click();
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 3 expenses and 1 payment into Home.");
  await page.getByTestId("sw-next").click();
  await page.getByTestId("sw-preview").click();
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 2 expenses and 0 payments into Lisbon trip.");
  await page.getByTestId("sw-next").click();
  await expect(page.getByTestId("sw-summary").getByRole("link")).toHaveCount(2);
});

test("test_desktop_group_settings_have_no_import_and_old_urls_redirect", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/settings`);
  await expect(page.getByTestId("settings-nav-members")).toBeVisible();
  await expect(page.getByTestId("settings-nav-imports")).toHaveCount(0);
  await expect(page.getByTestId("splitwise-import-link")).toHaveCount(0);
  await page.goto(`/g/${HOME}/splitwise-import`);
  await expect(page).toHaveURL(new RegExp(`/import\\?source=splitwise-csv&group=${HOME}$`));
  await expect(page.getByTestId("import-group")).toHaveValue(String(HOME));
  await page.goto("/account");
  await expect(page).toHaveURL(/\/settings\?section=account$/);
});

// ---- 060: bank formats in Settings, import with one of mine, review before anything is added ----

const fixture = (name: string) => path.resolve(process.cwd(), "e2e/fixtures", name);

async function both060(page: Page, info: TestInfo, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shot(page, info, "060", `-${name}-desktop-${mode}`);
  }
  await page.emulateMedia({ colorScheme: "light" });
}

test("test_desktop_create_format_import_and_expenses_only_after_import", async ({ page }, testInfo) => {
  resetFixture("--with-bank-formats");
  await loginAsFixtureUser(page);
  await page.goto("/settings?section=bank-formats");
  await expect(page.getByRole("table", { name: "Bank formats" }).getByTestId("format-row")).toHaveCount(2);
  await both060(page, testInfo, "list");
  await page.getByTestId("create-format").click();
  const editor = page.getByTestId("bank-format-editor");
  await editor.getByTestId("format-name").fill("Wise EUR");
  await editor.getByLabel("Sample file").setInputFiles(fixture("wise_2026_12.csv"));
  // The 053 rule: a role dropdown above each sample column; a used role is not offered twice.
  await expect(editor.getByLabel("Role of Direction")).toHaveValue("direction");
  await expect(editor.getByLabel("Role of Status").locator("option", { hasText: /^Direction$/ })).toHaveCount(0);
  await editor.getByTestId("direction-NEUTRAL-skip").click();
  await expect(editor.getByTestId("preview-summary")).toContainText("10 payments out");
  await both060(page, testInfo, "create");
  await editor.getByTestId("save-format").click();
  await expect(page).toHaveURL(/\/settings\?section=bank-formats$/);

  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, fixture("wise_2026_12.csv"), "Wise EUR");
  await expect(page.getByTestId("upload-result")).toContainText("10 new to review");
  const review = page.getByRole("table", { name: "Bank rows to review" });
  await expect(review.locator("tbody tr[data-row]")).toHaveCount(10);
  await expect(review.getByTestId("row-hints").first()).toContainText("Category:");
  await both060(page, testInfo, "review");
  // Nothing is an expense until Import in review.
  const before = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { results: unknown[] };
  expect(before.results).toHaveLength(0);
  await page.getByTestId("import-chosen").click();
  const result = page.getByTestId("import-result");
  // The E2E fixture has EUR→USD rates only: the 8 EUR rows are added, the 2 GBP rows are
  // refused with no_rate (per row, nothing half-written) and stay for later.
  await expect(result).toContainText("8 added");
  await expect(result).toContainText("2 not added");
  await expect(result.getByTestId("import-refused")).toHaveCount(2);
  await expect(result.getByTestId("import-refused").first()).toContainText("no exchange rate for that day");
  const after = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { results: unknown[] };
  expect(after.results).toHaveLength(8);
});

test("test_desktop_mismatch_opens_the_editor_beside_the_review", async ({ page }, testInfo) => {
  resetFixture("--with-bank-formats");
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, fixture("revolut_review_nofee.csv"));
  await expect(page.getByTestId("format-mismatch")).toContainText("Missing columns: Fee");
  await both060(page, testInfo, "mismatch");
  await page.getByRole("button", { name: "Edit format with this file" }).click();
  const panel = page.getByRole("dialog", { name: "Edit Revolut" });
  await expect(panel.getByTestId("diff-missing")).toContainText("Fee");
  await both060(page, testInfo, "mismatch-editor");
  await panel.getByTestId("save-format").click();
  await expect(page.getByTestId("upload-result")).toHaveText("3 new to review, 0 already imported");
});
