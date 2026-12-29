// Ticket 080 on the phone. Seed and checks: `lookAhead.ts`.
import { test } from "./fixtures";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";
import { checkCard, checkKnownBecomesSpent, checkNextThirtyDays, checkSpeed, lookAheadShots, nextThirtyDaysShots } from "./lookAhead";

test.beforeEach(async ({ page }) => {
  resetFixture("--with-look-ahead");
  await loginAsFixtureUser(page);
});

test("test_the_card_equals_the_api_and_follows_a_new_expense", async ({ page }) => {
  await checkCard(page);
  await expectNoHorizontalScroll(page);
});

test("test_a_known_payment_that_is_recorded_does_not_move_the_end", async ({ page }) => {
  await checkKnownBecomesSpent(page);
});

test("test_next_thirty_days", async ({ page }) => {
  await checkNextThirtyDays(page);
  await expectNoHorizontalScroll(page);
});

test("test_5000_expenses_are_looked_ahead_within_a_second", async ({ page }) => {
  await checkSpeed(page);
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await lookAheadShots(page, "phone");
    await nextThirtyDaysShots(page, "phone");
  });
});
