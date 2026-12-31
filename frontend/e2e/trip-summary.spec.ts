// Ticket 082 on the phone. Seed and checks: `tripSummary.ts`.
import { test } from "./fixtures";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";
import { tripId } from "./trip";
import { checkCompare, checkEverythingHidden, checkEverythingShown, checkJourney, checkOtherTrips, openSummary, ROME, summaryShots } from "./tripSummary";
import { recordExports } from "./yearReview";

test.beforeEach(async ({ page }) => {
  resetFixture("--with-finished-trip");
  await recordExports(page);
  await loginAsFixtureUser(page);
});

test("test_hidden_amounts_and_names_are_nowhere_in_the_file", async ({ page }) => {
  await checkEverythingHidden(page);
});

test("test_with_amounts_and_names_the_same_readers_find_them", async ({ page }) => {
  await checkEverythingShown(page);
});

test("test_from_finished_to_settled_and_back_by_a_late_expense", async ({ page }) => {
  await checkJourney(page);
});

test("test_only_a_finished_trip_has_a_summary", async ({ page }) => {
  await checkOtherTrips(page);
});

test("test_trips_are_compared_in_one_currency", async ({ page }) => {
  await checkCompare(page, "phone");
});

test("test_nothing_is_wider_than_the_phone", async ({ page }) => {
  await openSummary(page, await tripId(page, ROME));
  await expectNoHorizontalScroll(page);
  await page.goto("/trips");
  await page.getByTestId("trips-open").waitFor();
  await expectNoHorizontalScroll(page);
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await summaryShots(page, "phone");
  });
});
