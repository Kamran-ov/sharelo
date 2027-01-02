import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture } from "./helpers";
import { checkFinish, checkTwoPhones, checkWithoutSwitch, openList, shoppingShots } from "./shopping";

// Ticket 093 on a phone; offline: shopping-offline.spec.ts.
test("test_two_phones_see_each_other", async ({ page, browser }) => {
  test.setTimeout(90_000);
  resetFixture("--with-shopping");
  await loginAsFixtureUser(page);
  await checkTwoPhones(browser, page, { width: 390, height: 844 });
});

test("test_finishing_opens_the_add_form_with_groceries", async ({ page }) => {
  resetFixture("--with-shopping");
  await loginAsFixtureUser(page);
  const rows = async () => ((await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { results: { category: number }[] }).results;
  await checkFinish(page, async () => (await rows()).length);
  const tree = (await apiCall(page, "GET", "/categories/")) as { name: string; children: { id: number; name: string }[] }[];
  const groceries = tree.find((p) => p.name === "Food and drink")!.children.find((k) => k.name === "Groceries")!;
  expect((await rows())[0].category).toBe(groceries.id);
});

test("test_groups_without_the_switch_look_as_before", async ({ page }) => {
  resetFixture();
  await loginAsFixtureUser(page);
  await checkWithoutSwitch(page, "phone");
});

for (const width of [360, 390])
  test(`test_six_tabs_fit_at_${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    resetFixture("--with-shopping");
    await loginAsFixtureUser(page);
    await openList(page);
    const nav = page.getByRole("navigation", { name: "Group" });
    await expect(nav.getByRole("link")).toHaveCount(6);
    const cut = await nav.getByRole("link").evaluateAll((links) => links.filter((a) => a.scrollWidth > a.clientWidth).map((a) => a.textContent));
    expect(cut).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });

test("test_screens_of_the_shopping_list", async ({ page }) => {
  test.setTimeout(120_000);
  resetFixture("--with-shopping");
  await loginAsFixtureUser(page);
  await shoppingShots(page, "phone");
});
