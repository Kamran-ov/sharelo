// Ticket 081 on the desktop at 1440×900. Seed and checks: `trip.ts`.
import { test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";
import { checkFigure, checkNothingSet, checkSetting, tripShots } from "./trip";

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(async ({ page }) => {
  resetFixture("--with-trip");
  await loginAsFixtureUser(page);
});

test("test_the_figure_equals_the_api_and_follows_an_expense_and_its_choice", async ({ page }) => {
  await checkFigure(page, "desktop");
});

test("test_dates_and_budgets_are_set", async ({ page }) => {
  await checkSetting(page, "desktop");
});

test("test_a_trip_group_without_dates_or_budget_looks_as_before_except_its_settings", async ({ page }) => {
  await checkNothingSet(page, "desktop");
});

test.describe("screens", () => {
  test.use({ deviceScaleFactor: 2 }); // for people to look at
  test("test_screens", async ({ page }) => {
    await tripShots(page, "desktop");
  });
});
