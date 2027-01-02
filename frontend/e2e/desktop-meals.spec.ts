import { test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";
import { checkFavouritesAndPlan, checkFoodRules, checkTheWholeMeal, mealShots } from "./meals";

// Ticket 096 on a computer; the phone's spec is meals.spec.ts.
test.use({ viewport: { width: 1440, height: 900 } });

test("test_desktop_suggest_missing_to_the_list_cooked_and_the_pantry_is_lower", async ({ page, browser }) => {
  test.setTimeout(90_000);
  resetFixture("--with-meals", "--with-operator");
  await loginAsFixtureUser(page);
  await checkTheWholeMeal(page, browser);
});

test("test_desktop_favourites_and_two_planned_meals_with_the_same_pasta", async ({ page }) => {
  test.setTimeout(60_000);
  resetFixture("--with-meals");
  await loginAsFixtureUser(page);
  await checkFavouritesAndPlan(page);
});

test("test_desktop_a_never_use_product_is_in_no_idea", async ({ page }) => {
  resetFixture("--with-meals");
  await loginAsFixtureUser(page);
  await checkFoodRules(page);
});

test("test_desktop_screens_of_meals", async ({ page }) => {
  test.setTimeout(120_000);
  resetFixture("--with-meals");
  await loginAsFixtureUser(page);
  await mealShots(page, "desktop");
});
