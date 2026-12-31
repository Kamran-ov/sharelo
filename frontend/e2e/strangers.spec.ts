// Ticket 084 on the phone. Seed and checks: `strangers.ts`.
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, resetFixture } from "./helpers";
import { checkBlocked, checkLegalPages, checkSignUpCloses, checkTheDayIsFull, legalShots, openFullDay, openUnconfirmed, operator, strangerShots } from "./strangers";

test.beforeEach(() => resetFixture("--with-operator"));

test("test_a_full_day_keeps_the_expense_and_says_why", async ({ page, browser }) => {
  await checkTheDayIsFull(page, browser);
});

test("test_a_blocked_account_is_signed_out", async ({ page, browser }) => {
  await checkBlocked(page, browser);
});

test("test_closing_sign_up_works_at_once", async ({ page, browser }) => {
  await checkSignUpCloses(page, browser);
});

test("test_privacy_and_terms_signed_out", async ({ page }) => {
  await checkLegalPages(page);
});

test("test_nothing_is_wider_than_the_phone", async ({ page, browser }) => {
  for (const path of ["/privacy", "/terms"]) {
    await page.goto(path);
    await expect(page.getByTestId("legal-links")).toBeVisible();
    await expectNoHorizontalScroll(page);
  }
  await openFullDay(page);
  await expectNoHorizontalScroll(page);
  await page.context().clearCookies();
  await openUnconfirmed(page);
  await expectNoHorizontalScroll(page);
  const boss = await operator(browser, { width: 390, height: 844 });
  await expectNoHorizontalScroll(boss);
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page, browser }) => {
    test.slow();
    await strangerShots(page, browser, "phone");
  });
  test("test_screens_of_privacy_and_terms", async ({ page }) => {
    await legalShots(page, "phone");
  });
});
