import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

// Ticket 058 (desktop, 1440×900): Import in the sidebar under Home, above the groups; two
// Splitwise groups imported in one run from the new page (the 046 fake: Casa 7100, Lisbon 7200).
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

test("test_desktop_import_from_sidebar_two_groups_in_one_run", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.getByTestId("sidebar-import").click();
  await expect(page).toHaveURL(/\/import$/);
  await page.getByTestId("import-source-splitwise-api").click();
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shot(page, testInfo, "058", `-desktop-${mode}`);
  }
  await page.emulateMedia({ colorScheme: "light" });
  await page.getByTestId("sw-key").fill("e2e-good");
  await page.getByTestId("sw-fetch").click();
  await page.getByTestId("sw-tick-7100").check();
  await page.getByTestId("sw-target-existing-7100").check();
  await page.getByTestId("sw-existing-7100").selectOption(String(HOME));
  await page.getByTestId("sw-tick-7200").check();
  await page.getByTestId("sw-start").click();
  await page.getByTestId("sw-preview").click();
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 3 expenses and 1 payment into Home.");
  await page.getByTestId("sw-next").click();
  await page.getByTestId("sw-preview").click();
  await page.getByTestId("sw-import").click();
  await expect(page.getByTestId("sw-result")).toContainText("Imported 2 expenses and 0 payments into Lisbon trip.");
  await page.getByTestId("sw-next").click();
  await expect(page.getByTestId("sw-summary").getByRole("link")).toHaveCount(2);
});

test("test_desktop_group_settings_have_no_import_and_old_urls_redirect", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/settings`);
  await expect(page.getByTestId("settings-nav-members")).toBeVisible();
  await expect(page.getByTestId("settings-nav-imports")).toHaveCount(0);
  await expect(page.getByTestId("splitwise-import-link")).toHaveCount(0);
  await page.goto(`/g/${HOME}/splitwise-import`);
  await expect(page).toHaveURL(new RegExp(`/import\\?source=splitwise-csv&group=${HOME}$`));
  await expect(page.getByTestId("import-group")).toHaveValue(String(HOME));
  await page.goto("/account");
  await expect(page).toHaveURL(/\/settings\?section=account$/);
});
