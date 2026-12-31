// Ticket 083 on the desktop at 1440×900. Seed and checks: `pay.ts`.
import { test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";
import { clearMail } from "./mail";
import { checkEnteringDetails, checkOpeningALinkRecordsNothing, checkQrCode, checkRemindTwice, checkTwoTabsRecordOnce, payShots } from "./pay";

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(async ({ page }) => {
  clearMail();
  resetFixture("--with-payment-details");
  await loginAsFixtureUser(page);
});

test("test_opening_a_payment_link_leaves_the_balances_unchanged", async ({ page }) => {
  await checkOpeningALinkRecordsNothing(page);
});

test("test_yes_in_two_tabs_records_one_payment", async ({ page }) => {
  await checkTwoTabsRecordOnce(page);
});

test("test_the_code_on_the_screen_is_the_servers", async ({ page }) => {
  await checkQrCode(page);
});

test("test_details_need_the_password_and_send_a_mail", async ({ page }) => {
  await checkEnteringDetails(page, "desktop");
});

test("test_a_second_reminder_says_when_the_next_one_is_possible", async ({ page }) => {
  await checkRemindTwice(page);
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await payShots(page, "desktop");
  });
});
