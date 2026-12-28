// Ticket 072 on the desktop at 1440×900. Seed and checks: `exports.ts`.
import { checkCompare, checkFailureStaysOnThePage, checkFileEqualsList, checkYear, choose, openExport, shots } from "./exports";
import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture } from "./helpers";

test.use({ viewport: { width: 1440, height: 900 } });

test("test_the_file_holds_exactly_the_filtered_list", async ({ page }) => {
  test.slow();
  resetFixture("--with-export");
  await loginAsFixtureUser(page);
  await checkFileEqualsList(page, "desktop");
});

test("test_a_failed_export_stays_on_the_page", async ({ page }) => {
  resetFixture("--with-export");
  await loginAsFixtureUser(page);
  await checkFailureStaysOnThePage(page);
});

test("test_the_compare_table_is_the_page", async ({ page }) => {
  resetFixture("--with-export");
  await loginAsFixtureUser(page);
  await checkCompare(page);
});

test("test_the_year_table_is_the_page", async ({ page }) => {
  resetFixture("--with-year-review");
  await loginAsFixtureUser(page);
  await checkYear(page);
});

test("test_screens", async ({ page }) => {
  resetFixture("--with-export");
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses?q=market`);
  await expect(page.getByTestId("footer-total")).toBeVisible();
  const form = await openExport(page);
  await shots(page, "desktop-export-excel");
  await choose(form, { file: "CSV", separator: "Comma", payments: true });
  await shots(page, "desktop-export-csv");
  await page.goto(`/g/${HOME}/insights?view=month&period=2026-04&scope=home&tab=compare`);
  await expect(page.getByRole("button", { name: "Export table" })).toBeEnabled();
  await shots(page, "desktop-compare");
});
