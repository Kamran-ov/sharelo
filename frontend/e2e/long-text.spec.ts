// Ticket 044 class 32: the longest texts the data can hold, at 390 px, on every card that shows
// them. Seed: `e2e_reset --with-long-text` (backend LONG_SHOP, LONG_CENTS, longest_category).
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, homeScope, loginAsFixtureUser, resetFixture, shot } from "./helpers";

// 051: these journeys are Home Insights; the tab now opens "This group" by default.
test.beforeEach(({ page }) => homeScope(page));

const LONG_SHOP = "SUPERMERCATOSUPERCONVENIENZAMEGASTOREVIALEDELLAREPUBBLICA123";

test.beforeEach(() => resetFixture("--with-long-text"));

test("test_long_shop_names_and_big_amounts_fit_390", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  const pages: [string, string][] = [
    ["expenses", "expense-row"],
    ["balances", ""],
    ["recurring", ""],
    ["insights", ""],
    ["settings", ""],
    ["bank-import", ""],
  ];
  for (const [tab] of pages) {
    await page.goto(`/g/${HOME}/${tab}`);
    await expect(page.getByRole("navigation", { name: "Group" })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expectNoHorizontalScroll(page);
    await shot(page, testInfo, "044", `-${tab}`);
  }
  // The texts really are on the pages checked above (not an empty page that trivially fits).
  await page.goto(`/g/${HOME}/expenses`);
  const row = page.getByTestId("expense-row").filter({ hasText: LONG_SHOP });
  await expect(row).toContainText("12,345.67");
  await page.goto(`/g/${HOME}/bank-import`);
  await expect(page.getByText(LONG_SHOP).first()).toBeVisible();
  await expect(page.getByText("12,345.67").first()).toBeVisible();
  await page.goto(`/g/${HOME}/recurring`);
  await expect(page.getByText(LONG_SHOP).first()).toBeVisible();
  await page.goto(`/g/${HOME}/insights`);
  await expect(page.getByText("12,345.67").first()).toBeVisible();
  await page.goto(`/g/${HOME}/expenses`);
  await row.click();
  await expect(page.getByRole("dialog", { name: "Edit expense" })).toBeVisible();
  await expectNoHorizontalScroll(page);
  await shot(page, testInfo, "044", "-edit-sheet");
});
