// Ticket 091 on the desktop at 1440×900. Checks: `tripCreate.ts`.
import { test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";
import { checkCreate, checkPlainTrip, checkWrongDates, createShots } from "./tripCreate";

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(async ({ page }) => {
  resetFixture();
  await loginAsFixtureUser(page);
});

test("test_a_trip_is_created_with_its_dates_and_budgets", async ({ page }) => {
  await checkCreate(page);
});

test("test_a_trip_is_created_without_details", async ({ page }) => {
  await checkPlainTrip(page, "desktop");
});

test("test_end_before_start_creates_no_group_and_loses_nothing", async ({ page }) => {
  await checkWrongDates(page);
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await createShots(page, "desktop");
  });
});
