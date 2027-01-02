import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture } from "./helpers";
import { checkFinish, checkTwoPhones, checkWithoutSwitch, openList, shoppingShots } from "./shopping";

// Ticket 093 on a computer; the phone's spec is shopping.spec.ts.
test.use({ viewport: { width: 1440, height: 900 } });

test("test_desktop_two_browsers_see_each_other", async ({ page, browser }) => {
  test.setTimeout(90_000);
  resetFixture("--with-shopping");
  await loginAsFixtureUser(page);
  await checkTwoPhones(browser, page, { width: 1440, height: 900 });
  await expect(page.locator("[data-desktop-screen=shopping]")).toBeVisible();
});

test("test_desktop_finishing_opens_the_add_form", async ({ page }) => {
  resetFixture("--with-shopping");
  await loginAsFixtureUser(page);
  await checkFinish(page, async () => ((await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { results: unknown[] }).results.length);
});

test("test_desktop_groups_without_the_switch_look_as_before", async ({ page }) => {
  resetFixture();
  await loginAsFixtureUser(page);
  await checkWithoutSwitch(page, "desktop");
});

test("test_desktop_screens_of_the_shopping_list", async ({ page }) => {
  test.setTimeout(120_000);
  resetFixture("--with-shopping");
  await loginAsFixtureUser(page);
  await openList(page);
  await shoppingShots(page, "desktop");
});
