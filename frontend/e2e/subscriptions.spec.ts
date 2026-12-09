import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, homeScope, loginAsFixtureUser, resetFixture } from "./helpers";

// 051: these journeys are Home Insights; the tab now opens "This group" by default.
test.beforeEach(({ page }) => homeScope(page));

// Ticket 031. `e2e_reset --with-subscriptions`: rent 950 monthly, Netflix 17.99 monthly,
// insurance 240 yearly, each 50/50 with the flatmate Flo (no profile), a PAUSED gym, and shop
// expenses dated today, so the current month (the page's default) shows them.
test.beforeEach(() => resetFixture("--with-subscriptions"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/031");

async function snap(page: Page, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

async function openInsights(page: Page) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/insights`);
  await expect(page.getByTestId("hero-total")).toBeVisible();
}

test("test_subscriptions_card", async ({ page }) => {
  await openInsights(page);
  const card = page.getByRole("region", { name: "Subscriptions" });
  await card.scrollIntoViewIfNeeded();
  await expect(card.getByTestId("subscriptions-total")).toHaveText("5,927.94 / year · 494.00 / month");
  await expect(card.getByTestId("subscription-row")).toHaveText([/Rent\s*monthly\s*5,700\.00/, /Insurance\s*yearly\s*120\.00/, /Netflix\s*monthly\s*107\.94/]);
  await expect(card).not.toContainText("Gym");
  await expectNoHorizontalScroll(page);
  await card.evaluate((el) => el.scrollIntoView({ block: "start" }));
  await page.evaluate(() => window.scrollBy(0, -16));
  await snap(page, "subscriptions");

  await card.getByRole("link", { name: /Rent/ }).click();
  await expect(page).toHaveURL(/\/recurring#rule-\d+$/);
  const id = new URL(page.url()).hash.slice(1);
  await expect(page.locator(`#${id}`)).toContainText("Rent");
});

test("test_top_shops_card_opens_filtered_list", async ({ page }) => {
  await openInsights(page);
  const card = page.getByRole("region", { name: "Top shops" });
  await card.scrollIntoViewIfNeeded();
  await expect(card.getByTestId("shop-row")).toHaveText([/Esselunga\s*2 visits\s*100\.00/, /Bar Mario\s*1 visit\s*15\.00/]);
  await expectNoHorizontalScroll(page);
  await card.evaluate((el) => el.scrollIntoView({ block: "start" }));
  await page.evaluate(() => window.scrollBy(0, -16));
  await snap(page, "top-shops");

  await card.getByRole("link", { name: /Esselunga/ }).click();
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/expenses\\?merchant=esselunga`));
  await expect(page.getByTestId("chip-merchant")).toContainText("Shop: Esselunga");
  await expect(page.getByText("ESSELUNGA SPA 4417")).toBeVisible();
  await expect(page.getByText("Esselunga 0921")).toBeVisible();
  await expect(page.getByText("Bar Mario")).toHaveCount(0);
  await expectNoHorizontalScroll(page);
  await page.emulateMedia({ colorScheme: "light" });
  await page.screenshot({ path: path.join(SHOTS, "shop-filter-light.png") });

  await page.getByRole("button", { name: "Remove filter Shop: Esselunga" }).click();
  await expect(page.getByText("Bar Mario")).toBeVisible();
  await expect(page.getByTestId("chip-merchant")).toHaveCount(0);
});
