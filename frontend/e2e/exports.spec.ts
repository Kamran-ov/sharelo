// Ticket 072 on the phone (390×844). Seed and checks: `exports.ts`.
import { checkCompare, checkFailureStaysOnThePage, checkFileEqualsList, checkYear, choose, openExport, shots } from "./exports";
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture } from "./helpers";

test("test_the_file_holds_exactly_the_filtered_list", async ({ page }) => {
  test.slow();
  resetFixture("--with-export");
  await loginAsFixtureUser(page);
  await checkFileEqualsList(page, "phone");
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
  await expect(page.getByTestId("result-bar")).toBeVisible();
  await expectNoHorizontalScroll(page);
  await shots(page, "phone-expenses");
  const form = await openExport(page);
  await shots(page, "phone-export-excel");
  await choose(form, { file: "CSV", separator: "Semicolon", payments: true });
  await expectNoHorizontalScroll(page);
  await shots(page, "phone-export-csv");
});
