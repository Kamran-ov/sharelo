import path from "node:path";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, homeScope, loginAsFixtureUser, resetFixture } from "./helpers";

// 051: these journeys are Home Insights; the tab now opens "This group" by default.
test.beforeEach(({ page }) => homeScope(page));

// Ticket 038: a failed fetch is "Could not load … Retry", never "Nothing spent". Figures from
// `e2e_reset --with-insights` (Food and drink in November 2026 = 486.40).
test.beforeEach(() => resetFixture("--with-insights"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/038");
const ANALYTICS = "**/api/home/analytics/**";

test("test_insights_category_failure_shows_retry_and_retry_recovers", async ({ page }) => {
  await loginAsFixtureUser(page);
  // The category id comes from the real page; read it before the stub goes in.
  await page.goto(`/g/${HOME}/insights?view=month&period=2026-11`);
  const food = page.getByRole("link", { name: "Food and drink: 486.40" });
  await expect(food).toBeVisible();
  const href = (await food.getAttribute("href")) ?? "";

  await page.route(ANALYTICS, (route) => route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ code: "server_error", detail: "stubbed" }) }));
  await page.goto(href);
  const notice = page.getByRole("status").filter({ hasText: "Could not load this category." });
  await expect(notice).toBeVisible();
  await expect(notice.getByRole("button", { name: "Retry" })).toBeEnabled();
  await expect(page.getByText(/Nothing spent/)).toHaveCount(0);
  await expect(page.getByTestId("hero-total")).toHaveCount(0);
  await expectNoHorizontalScroll(page);
  await page.screenshot({ path: path.join(SHOTS, "insights-category-failed.png") });

  await page.unroute(ANALYTICS);
  await notice.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByTestId("hero-total")).toHaveText("486.40");
  await expect(page.getByRole("link", { name: "Groceries: 312.80" })).toBeVisible();
  await expect(page.getByText(/Could not load/)).toHaveCount(0);
  await page.screenshot({ path: path.join(SHOTS, "insights-category-retry.png") });
});
