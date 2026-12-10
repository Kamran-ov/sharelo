import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture } from "./helpers";

// Ticket 052 KEY (e2e half): at phone width (the `phone` project, 390×844) the desktop shell is
// never shown; the phone layout is exactly the one before 052.
test.beforeEach(() => resetFixture());

test("test_phone_width_shows_the_phone_shell_not_the_desktop_one", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByRole("navigation", { name: "Group" })).toBeVisible();
  await expect(page.getByLabel("Add expense")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Sidebar" })).toHaveCount(0);
  await expect(page.getByRole("searchbox", { name: "Search", exact: true })).toHaveCount(0);
  const root = await page.locator("[data-layout]").boundingBox();
  expect(root!.width).toBeLessThanOrEqual(480);
  await expect(page.locator("[data-layout]")).toHaveAttribute("data-layout", "phone");
});
