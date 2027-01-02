import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture } from "./helpers";
import { checkTheWholeRound, checkTwoPantries, checkUseSoon, emptyShot, openPantry, pantryShots } from "./pantry";

// Ticket 094 on a phone; offline: pantry-offline.spec.ts.
const switchOn = (page: Parameters<typeof apiCall>[0]) => apiCall(page, "PATCH", `/groups/${HOME}/`, { pantry_on: true });

test("test_the_whole_round", async ({ page }) => {
  test.setTimeout(90_000);
  resetFixture();
  await loginAsFixtureUser(page);
  await switchOn(page);
  await checkTheWholeRound(page, "phone");
});

test("test_two_phones_see_each_others_pantry", async ({ page, browser }) => {
  test.setTimeout(90_000);
  resetFixture("--with-pantry");
  await loginAsFixtureUser(page);
  await checkTwoPantries(browser, page, { width: 390, height: 844 });
});

test("test_use_soon_says_what_is_an_estimate", async ({ page }) => {
  resetFixture("--with-pantry");
  await loginAsFixtureUser(page);
  await checkUseSoon(page);
});

for (const width of [360, 390])
  test(`test_long_names_fit_at_${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    resetFixture("--with-pantry");
    await loginAsFixtureUser(page);
    await openPantry(page);
    await page.getByLabel("Add to the pantry").fill("Extraordinarilylongproductnamewithoutaspace and some more words 999999 kg");
    await page.getByRole("button", { name: "Add", exact: true }).click();
    await expect(page.getByTestId("pantry-line").filter({ hasText: "Extraordinarily" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    // The one-tap buttons: big enough for a thumb, and no word is cut.
    const buttons = await page.getByTestId("pantry-line").getByRole("button", { name: /: (used up|half left|little left|opened)$/ }).evaluateAll((all) =>
      all.map((b) => ({ text: b.textContent, height: b.getBoundingClientRect().height, cut: b.scrollWidth > b.clientWidth })),
    );
    expect(buttons.length).toBeGreaterThan(20);
    expect(buttons.filter((b) => b.height < 44 || b.cut)).toEqual([]);
    // Six tabs as before, and the one of the list is lit.
    const nav = page.getByRole("navigation", { name: "Group" });
    await expect(nav.getByRole("link")).toHaveCount(6);
    await expect(nav.getByRole("link", { name: "Shopping" })).toHaveClass(/text-primary/);
  });

test("test_screens_of_the_pantry", async ({ page }) => {
  test.setTimeout(120_000);
  resetFixture("--with-pantry");
  await loginAsFixtureUser(page);
  await pantryShots(page, "phone");
});

test("test_screen_of_an_empty_pantry", async ({ page }) => {
  resetFixture();
  await loginAsFixtureUser(page);
  await switchOn(page);
  await emptyShot(page, "phone");
});
