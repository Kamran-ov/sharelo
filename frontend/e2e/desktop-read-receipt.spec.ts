import { test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";
import { checkFinishWithReceipt, checkOneCallOnBothWays, checkTheWholeReceipt, limitShot, operatorShot, readingShots } from "./readReceipt";

// Ticket 095 on a computer; the phone's spec is read-receipt.spec.ts.
const SCREEN = { width: 1440, height: 900 };
test.use({ viewport: SCREEN });

test("test_desktop_a_receipt_of_40_lines_goes_into_the_pantry_once", async ({ page }) => {
  test.setTimeout(90_000);
  resetFixture("--with-ai");
  await loginAsFixtureUser(page);
  await checkTheWholeReceipt(page, "desktop");
});

test("test_desktop_the_same_photo_is_read_once_on_both_ways", async ({ page, browser }) => {
  test.setTimeout(90_000);
  resetFixture("--with-ai", "--with-operator");
  await loginAsFixtureUser(page);
  await checkOneCallOnBothWays(page, browser, "desktop");
});

test("test_desktop_finish_shopping_with_a_receipt", async ({ page }) => {
  resetFixture("--with-ai");
  await loginAsFixtureUser(page);
  await checkFinishWithReceipt(page, "desktop");
});

test("test_desktop_screens_of_reading_a_receipt", async ({ page, browser }) => {
  test.setTimeout(120_000);
  resetFixture("--with-ai");
  await loginAsFixtureUser(page);
  await readingShots(page, "desktop");
  resetFixture("--with-ai-used-up", "--with-operator");
  await loginAsFixtureUser(page);
  await limitShot(page, "desktop");
  await operatorShot(browser, SCREEN, "desktop");
});
