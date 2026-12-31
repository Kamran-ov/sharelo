// Ticket 084 on the desktop. Seed and checks: `strangers.ts`.
import { expect, test } from "./fixtures";
import { resetFixture } from "./helpers";
import { checkBlocked, checkLegalPages, checkTheDayIsFull, legalShots, openUnconfirmed, strangerShots } from "./strangers";

test.beforeEach(() => resetFixture("--with-operator"));

test("test_a_full_day_keeps_the_expense_and_says_why", async ({ page, browser }) => {
  await checkTheDayIsFull(page, browser);
});

test("test_a_blocked_account_is_signed_out", async ({ page, browser }) => {
  await checkBlocked(page, browser);
});

test("test_privacy_and_terms_signed_out", async ({ page }) => {
  await checkLegalPages(page);
});

test("test_an_unconfirmed_account_cannot_invite", async ({ page }) => {
  await openUnconfirmed(page);
  await expect(page.getByRole("button", { name: "Replace link" })).toHaveCount(0);
});

test.describe("screens", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test("test_screens", async ({ page, browser }) => {
    test.slow();
    await strangerShots(page, browser, "desktop");
  });
  test("test_screens_of_privacy_and_terms", async ({ page }) => {
    await legalShots(page, "desktop");
  });
});
