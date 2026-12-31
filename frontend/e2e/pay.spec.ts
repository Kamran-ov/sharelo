// Ticket 083 on the phone. Seed and checks: `pay.ts`.
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";
import { clearMail } from "./mail";
import {
  checkEnteringDetails,
  checkOpeningALinkRecordsNothing,
  checkQrCode,
  checkRemindTwice,
  checkTwoTabsRecordOnce,
  openDetails,
  openPay,
  openRemind,
  payShots,
} from "./pay";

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
  await checkEnteringDetails(page, "phone");
});

test("test_a_second_reminder_says_when_the_next_one_is_possible", async ({ page }) => {
  await checkRemindTwice(page);
});

test("test_nothing_is_wider_than_the_phone", async ({ page }) => {
  await openPay(page);
  await page.getByRole("button", { name: "Show QR code" }).click();
  await expect(page.getByTestId("pay-qr")).toBeVisible();
  await expectNoHorizontalScroll(page);
  await openRemind(page);
  await expectNoHorizontalScroll(page);
  await openDetails(page, "phone");
  await expectNoHorizontalScroll(page);
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await payShots(page, "phone");
  });
});
