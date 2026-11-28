import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, shot } from "./helpers";

test.beforeEach(() => resetFixture());

test("test_settings_shows_deployed_version", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/settings`);
  const version = page.getByTestId("app-version");
  // BACKEND_ENV in playwright.config.ts stands in for the server's .release.env.
  await expect(version).toHaveText("Version e2e1234, deployed 28 Nov 2026");
  await version.scrollIntoViewIfNeeded();
  await expectNoHorizontalScroll(page);
  await shot(page, testInfo, "024");
});
