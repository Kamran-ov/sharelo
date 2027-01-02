import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture } from "./helpers";
import { checkTheWholeRound, checkTwoPantries, checkUseSoon, emptyShot, pantryShots } from "./pantry";

// Ticket 094 on a computer; the phone's spec is pantry.spec.ts.
test.use({ viewport: { width: 1440, height: 900 } });
const switchOn = (page: Parameters<typeof apiCall>[0]) => apiCall(page, "PATCH", `/groups/${HOME}/`, { pantry_on: true });

test("test_desktop_the_whole_round", async ({ page }) => {
  test.setTimeout(90_000);
  resetFixture();
  await loginAsFixtureUser(page);
  await switchOn(page);
  await checkTheWholeRound(page, "desktop");
  await expect(page.locator("[data-desktop-screen=pantry]")).toBeVisible();
});

test("test_desktop_two_browsers_see_each_others_pantry", async ({ page, browser }) => {
  test.setTimeout(90_000);
  resetFixture("--with-pantry");
  await loginAsFixtureUser(page);
  await checkTwoPantries(browser, page, { width: 1440, height: 900 });
});

test("test_desktop_use_soon_says_what_is_an_estimate", async ({ page }) => {
  resetFixture("--with-pantry");
  await loginAsFixtureUser(page);
  await checkUseSoon(page);
});

test("test_desktop_screens_of_the_pantry", async ({ page }) => {
  test.setTimeout(120_000);
  resetFixture("--with-pantry");
  await loginAsFixtureUser(page);
  await pantryShots(page, "desktop");
});

test("test_desktop_screen_of_an_empty_pantry", async ({ page }) => {
  resetFixture();
  await loginAsFixtureUser(page);
  await switchOn(page);
  await emptyShot(page, "desktop");
});
