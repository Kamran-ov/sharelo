// Ticket 063 on the desktop at 1440×900. Seed and figures: `insights-people.spec.ts`.
import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture } from "./helpers";
import { comparePeople, lisbonId, NOV, openPeople, peopleShots } from "./people";

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture("--with-people"));

const snap = peopleShots("desktop");

test("test_click_a_persons_category_bar_opens_a_list_with_the_same_total", async ({ page }) => {
  await openPeople(page, HOME, `${NOV}&scope=home&tab=compare`);
  await page.getByRole("link", { name: /^Bea, Food and drink: 128.33/ }).click();
  await expect(page).toHaveURL(/\/expenses\?/);
  await expect(page.getByTestId("footer-share")).toContainText("Bea’s share 128.33");
  await expect(page.getByRole("combobox", { name: "Share of" })).toHaveValue("2");
  await page.goBack();
  await expect(page.getByTestId("desktop-compare")).toBeVisible();
});

test("test_a_persons_panels_end_in_lists_with_the_same_total", async ({ page }) => {
  await openPeople(page, HOME, `${NOV}&scope=home&person=2`);
  await expect(page.getByTestId("kpi-total")).toHaveText("168.33");
  await page.getByRole("button", { name: /^Food and drink · 95.00/ }).first().click();
  await expect(page.getByTestId("category-panel").getByTestId("panel-figure")).toContainText("95.00");
  await expect(page.getByTestId("panel-footer")).toHaveText("95.00");
  await page.keyboard.press("Escape");
  await page.goBack();
  await page.getByRole("button", { name: /^Lisbon · 33.33/ }).first().click();
  await expect(page.getByTestId("trip-panel").getByTestId("panel-figure")).toContainText("33.33");
  await expect(page.getByTestId("panel-footer")).toHaveText("33.33");
});

/** Every person's cards, bars and columns as "label: amount". */
async function figures(page: Page): Promise<string[]> {
  await expect(page.getByTestId("person-card").first()).toBeVisible();
  await expect(page.getByTestId("people-category").first()).toBeVisible();
  // The over-time chart has its own request (6 months on the phone, 12 on the desktop).
  await expect(page.getByTestId("people-mark").first()).toBeAttached();
  const labels = await page.locator("section a[aria-label$='show expenses']").evaluateAll((els) => els.map((e) => e.getAttribute("aria-label") ?? ""));
  return labels.sort();
}

test("test_desktop_people_numbers_equal_phone_numbers", async ({ page }) => {
  await loginAsFixtureUser(page);
  const lisbon = await lisbonId(page);
  for (const url of [`/g/${HOME}/insights?${NOV}&scope=home&tab=compare`, `/g/${lisbon}/insights?${NOV}&scope=group&tab=compare`]) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(url);
    const desktop = await figures(page);
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByTestId("desktop-compare")).toHaveCount(0);
    expect(await figures(page)).toEqual(desktop);
    expect(desktop.length).toBeGreaterThan(8);
  }
  // and one person on the Overview
  await page.goto(`/g/${HOME}/insights?${NOV}&scope=home&person=1`);
  await expect(page.getByTestId("hero-total")).toHaveText("113.35");
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.getByTestId("kpi-total")).toHaveText("113.35");
});

test("test_share_of_filter_works_from_the_filter_row", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses?from=2026-11-01&to=2026-11-30`);
  await page.getByRole("combobox", { name: "Share of" }).selectOption({ label: "Alice" });
  await expect(page.getByTestId("footer-share")).toContainText("Alice’s share 80.01");
  await page.getByRole("combobox", { name: "Shared or personal" }).selectOption({ label: "Personal" });
  await expect(page.getByTestId("footer-share")).toContainText("Alice’s share 15.00");
});

test("test_screens", async ({ page }) => {
  await loginAsFixtureUser(page);
  const lisbon = await lisbonId(page);
  for (const [name, url] of comparePeople(lisbon)) {
    await page.goto(url);
    await expect(page.getByTestId("person-filter").or(page.getByTestId("person-card").first())).toBeVisible();
    await snap(page, name);
  }
});
