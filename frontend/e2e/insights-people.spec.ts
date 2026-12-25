// Ticket 063 on the phone: one person's Insights, Compare people, and the list behind a number.
// Seed: `e2e_reset --with-people` (docs/e2e.md): November 2026, Alice 80.01 at home + 33.34 in
// Lisbon, Bea 135.00 + 33.33, Tim (no account) 33.33 in Lisbon only.
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture } from "./helpers";
import { comparePeople, NOV, openPeople, peopleShots, lisbonId } from "./people";

test.beforeEach(() => resetFixture("--with-people"));

const snap = peopleShots("phone");

test("test_click_a_persons_category_bar_opens_a_list_with_the_same_total", async ({ page }) => {
  await openPeople(page, HOME, `${NOV}&scope=home&tab=compare`);
  const bar = page.getByRole("link", { name: /^Bea, Food and drink: 128.33/ }); // 50.00 + 45.00 + 30.00 + 3.33
  await bar.click();
  await expect(page).toHaveURL(/\/expenses\?/);
  await expect(page.getByTestId("result-bar")).toContainText("Bea’s share 128.33");
  await expect(page.getByTestId("chip-share")).toContainText("Share of Bea");
  await expectNoHorizontalScroll(page);
  await page.goBack();
  await expect(page.getByRole("link", { name: /^Bea, Food and drink: 128.33/ })).toBeVisible();
});

test("test_paid_and_personal_numbers_open_lists_with_the_same_total", async ({ page }) => {
  await openPeople(page, HOME, `${NOV}&scope=home&tab=compare`);
  await page.getByRole("link", { name: /^Alice paid: 165.01/ }).click(); // 100.01 + 15.00 + 40.00 + 10.00
  await expect(page.getByTestId("result-bar")).toContainText("Alice paid 165.01");
  await page.goBack();
  await page.getByRole("button", { name: "Personal only" }).click();
  await page.getByRole("link", { name: /^Bea spent: 40.00/ }).click();
  await expect(page.getByTestId("result-bar")).toContainText("Bea’s share 40.00");
  await expect(page.getByTestId("chip-kind")).toContainText("Personal");
});

test("test_a_person_on_the_overview_survives_reload_drill_down_and_back", async ({ page }) => {
  await openPeople(page, HOME, `${NOV}&scope=home`);
  await expect(page.getByTestId("hero-total")).toHaveText("281.68");
  await page.getByRole("group", { name: "Person" }).getByRole("button", { name: "Bea" }).click();
  await expect(page.getByTestId("hero-total")).toHaveText("168.33");
  await page.reload();
  await expect(page.getByTestId("hero-total")).toHaveText("168.33");
  await page.getByRole("link", { name: /^Food and drink: 95.00/ }).click(); // trips as one line
  await expect(page.getByTestId("hero-total")).toHaveText("95.00");
  await page.getByRole("link", { name: "See expenses" }).click();
  await expect(page.getByTestId("result-bar")).toContainText("Bea’s share 95.00");
  await page.goBack();
  await page.getByRole("link", { name: "Back to Insights" }).click();
  await expect(page.getByTestId("hero-total")).toHaveText("168.33");
  await page.getByRole("link", { name: /^Lisbon/ }).first().click();
  await expect(page.getByTestId("hero-total")).toHaveText("33.33");
  await page.getByRole("link", { name: "See expenses" }).click();
  await expect(page.getByTestId("result-bar")).toContainText("Bea’s share 33.33");
});

test("test_more_than_two_people_have_a_pair_picker_and_days", async ({ page }) => {
  await openPeople(page, await lisbonPage(page), `${NOV}&scope=group&tab=compare`, false);
  await expect(page.getByTestId("person-card")).toHaveCount(3);
  await expect(page.getByRole("group", { name: "Spent by day and person" })).toBeVisible();
  await page.getByRole("combobox", { name: "Second person" }).selectOption({ label: "Tim" });
  await expect(page.getByText(/Alice 0.01 more than Tim/).first()).toBeVisible();
  await expectNoHorizontalScroll(page);
});

async function lisbonPage(page: Parameters<typeof lisbonId>[0]) {
  await loginAsFixtureUser(page);
  return lisbonId(page);
}

test("test_screens", async ({ page }) => {
  await loginAsFixtureUser(page);
  const lisbon = await lisbonId(page);
  for (const [name, url] of comparePeople(lisbon)) {
    await page.goto(url);
    await expect(page.getByTestId("person-filter").or(page.getByTestId("person-card").first())).toBeVisible();
    await expectNoHorizontalScroll(page);
    await snap(page, name);
  }
});
