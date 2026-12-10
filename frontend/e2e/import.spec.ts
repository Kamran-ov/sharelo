import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

// Ticket 058 (phone): the Import page is app-level. It is reached from the groups header menu and
// from the app Settings; group settings no longer carry a Splitwise import; old URLs redirect.
test.beforeEach(() => resetFixture());

async function both(page: Page, info: TestInfo, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shot(page, info, "058", `-${name}-phone-${mode}`);
  }
  await page.emulateMedia({ colorScheme: "light" });
}

test("test_import_reachable_from_menu_and_app_settings_not_group_settings", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.getByTestId("groups-menu").click();
  await page.getByTestId("menu-import").click();
  await expect(page).toHaveURL(/\/import$/);
  await expect(page.getByTestId("import-choose")).toBeVisible();
  await page.getByTestId("import-source-splitwise-csv").click();
  await page.getByTestId("import-group").selectOption(String(HOME));
  await expect(page.getByTestId("splitwise-api-hint")).toBeVisible();
  await expectNoHorizontalScroll(page);
  await both(page, testInfo, "import");

  await page.goto("/settings");
  await page.getByTestId("settings-import-link").click();
  await expect(page).toHaveURL(/\/import$/);

  await page.goto(`/g/${HOME}/settings`);
  await expect(page.getByTestId("app-settings-link")).toBeVisible();
  await expect(page.getByTestId("splitwise-import-link")).toHaveCount(0);
  await expect(page.getByTestId("splitwise-api-import-link")).toHaveCount(0);
});

test("test_old_splitwise_urls_redirect_with_the_group_preselected", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/splitwise-import`);
  await expect(page).toHaveURL(new RegExp(`/import\\?source=splitwise-csv&group=${HOME}$`));
  await expect(page.getByTestId("import-group")).toHaveValue(String(HOME));
  await page.goto("/import/splitwise");
  await expect(page).toHaveURL(/\/import\?source=splitwise-api$/);
  await expect(page.getByTestId("sw-key")).toBeVisible();
  // ?group= preselects "Into an existing group" for a ticked Splitwise group
  await page.goto(`/import?source=splitwise-api&group=${HOME}`);
  await page.getByTestId("sw-key").fill("e2e-good");
  await page.getByTestId("sw-fetch").click();
  await page.getByTestId("sw-tick-7100").check();
  await expect(page.getByTestId("sw-target-existing-7100")).toBeChecked();
  await expect(page.getByTestId("sw-existing-7100")).toHaveValue(String(HOME));
});
