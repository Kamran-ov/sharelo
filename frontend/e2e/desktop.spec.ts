import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, quickAdd, resetFixture } from "./helpers";

// Ticket 034: the `desktop` project (1280×800, no touch) — a smoke run of the main journey.
test.beforeEach(() => resetFixture());

async function expectNoHorizontalScrollAt1280(page: import("@playwright/test").Page) {
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(1280);
}

test("test_desktop_sign_in_and_expenses_have_no_horizontal_scroll", async ({ page }) => {
  await loginAsFixtureUser(page);
  await expect(page.getByText("Home", { exact: true }).first()).toBeVisible();
  await expectNoHorizontalScrollAt1280(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByLabel("Add expense")).toBeEnabled();
  await expectNoHorizontalScrollAt1280(page);
});

test("test_desktop_added_expense_appears_in_the_list", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByLabel("Add expense")).toBeEnabled();
  await quickAdd(page, "24.90", "Desk lamp");
  await expect(page.getByTestId("expense-description").filter({ hasText: "Desk lamp" })).toBeVisible();
  await expectNoHorizontalScrollAt1280(page);
});
