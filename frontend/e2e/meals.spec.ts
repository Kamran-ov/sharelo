import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";
import { checkFavouritesAndPlan, checkFoodRules, checkTheWholeMeal, mealShots } from "./meals";
import { openPantry } from "./pantry";

// Ticket 096 on a phone; the computer's spec is desktop-meals.spec.ts.

test("test_suggest_missing_to_the_list_cooked_and_the_pantry_is_lower", async ({ page, browser }) => {
  test.setTimeout(90_000);
  resetFixture("--with-meals", "--with-operator");
  await loginAsFixtureUser(page);
  await checkTheWholeMeal(page, browser);
});

test("test_favourites_and_two_planned_meals_with_the_same_pasta", async ({ page }) => {
  test.setTimeout(60_000);
  resetFixture("--with-meals");
  await loginAsFixtureUser(page);
  await checkFavouritesAndPlan(page);
});

test("test_a_never_use_product_is_in_no_idea", async ({ page }) => {
  resetFixture("--with-meals");
  await loginAsFixtureUser(page);
  await checkFoodRules(page);
});

test("test_meals_fit_at_360", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  resetFixture("--with-meals");
  await loginAsFixtureUser(page);
  await openPantry(page);
  await page.getByRole("button", { name: "What can we cook?" }).click();
  await page.getByRole("button", { name: "Up to 3 to buy" }).click();
  await page.getByRole("button", { name: "Ask for ideas" }).click();
  await page.getByRole("button", { name: "I agree, ask for ideas" }).click();
  await expect(page.getByTestId("meal")).toHaveCount(4);
  await page.getByRole("button", { name: "Pasta with cream: show steps" }).click();
  await page.getByRole("button", { name: "Pasta with cream: plan it" }).click();
  await expectNoHorizontalScroll(page);
});

test("test_screens_of_meals", async ({ page }) => {
  test.setTimeout(120_000);
  resetFixture("--with-meals");
  await loginAsFixtureUser(page);
  await mealShots(page, "phone");
});
