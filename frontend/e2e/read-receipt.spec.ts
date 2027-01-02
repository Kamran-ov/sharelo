import { expect, test } from "./fixtures";
import { loginAs, loginAsFixtureUser, resetFixture } from "./helpers";
import { openPantry } from "./pantry";
import { checkFinishWithReceipt, checkOneCallOnBothWays, checkTheWholeReceipt, limitShot, operatorShot, photoInput, readingShots, review } from "./readReceipt";
import { PHOTO } from "./receipts";

// Ticket 095 on a phone; the computer's spec is desktop-read-receipt.spec.ts.
const PHONE = { width: 390, height: 844 };

test("test_a_receipt_of_40_lines_goes_into_the_pantry_once", async ({ page }) => {
  test.setTimeout(90_000);
  resetFixture("--with-ai");
  await loginAsFixtureUser(page);
  await checkTheWholeReceipt(page, "phone");
});

test("test_the_same_photo_is_read_once_on_both_ways", async ({ page, browser }) => {
  test.setTimeout(90_000);
  resetFixture("--with-ai", "--with-operator");
  await loginAsFixtureUser(page);
  await checkOneCallOnBothWays(page, browser, "phone");
});

test("test_finish_shopping_with_a_receipt", async ({ page }) => {
  resetFixture("--with-ai");
  await loginAsFixtureUser(page);
  await checkFinishWithReceipt(page, "phone");
});

test("test_who_was_not_switched_on_has_no_button", async ({ page }) => {
  resetFixture("--with-ai");
  await loginAs(page, "b@example.com");
  await openPantry(page);
  await expect(page.getByTestId("read-new-receipt")).toHaveCount(0);
});

test("test_long_names_fit_at_360", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  resetFixture("--with-ai");
  await loginAsFixtureUser(page);
  await openPantry(page);
  await photoInput(page, "phone").setInputFiles(PHOTO);
  await page.getByRole("button", { name: "I agree, read this receipt" }).click();
  await expect(review(page)).toContainText("Ricotta and spinach pastry with a rather long name for a phone");
  const box = page.getByTestId("read-receipt");
  expect(await box.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
});

test("test_screens_of_reading_a_receipt", async ({ page, browser }) => {
  test.setTimeout(120_000);
  resetFixture("--with-ai");
  await loginAsFixtureUser(page);
  await readingShots(page, "phone");
  resetFixture("--with-ai-used-up", "--with-operator");
  await loginAsFixtureUser(page);
  await limitShot(page, "phone");
  await operatorShot(browser, PHONE, "phone");
});
