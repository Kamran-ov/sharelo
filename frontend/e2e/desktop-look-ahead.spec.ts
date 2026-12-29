// Ticket 080 on the desktop at 1440×900. Seed and checks: `lookAhead.ts`.
import { test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";
import { checkCard, checkKnownBecomesSpent, checkNextThirtyDays, lookAheadShots, nextThirtyDaysShots } from "./lookAhead";

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(async ({ page }) => {
  resetFixture("--with-look-ahead");
  await loginAsFixtureUser(page);
});

test("test_the_card_equals_the_api_and_follows_a_new_expense", async ({ page }) => {
  await checkCard(page);
});

test("test_a_known_payment_that_is_recorded_does_not_move_the_end", async ({ page }) => {
  await checkKnownBecomesSpent(page);
});

test("test_next_thirty_days", async ({ page }) => {
  await checkNextThirtyDays(page);
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await lookAheadShots(page, "desktop");
    await nextThirtyDaysShots(page, "desktop");
  });
});
