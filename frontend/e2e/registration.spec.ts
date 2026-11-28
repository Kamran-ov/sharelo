import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll, resetFixture, shot } from "./helpers";

test.beforeEach(() => resetFixture());

test("test_login_offers_create_account_when_registration_allowed", async ({ page }, testInfo) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByLabel("Your name")).toBeVisible();
  await expectNoHorizontalScroll(page);
  await shot(page, testInfo, "025");
});

test("test_login_hides_create_account_when_registration_closed", async ({ page }, testInfo) => {
  // The e2e backend is open; this stands in for a closed server and a session without an invite.
  await page.route("**/api/me", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({ response, json: { ...body, registration_open: false, can_register: false } });
  });
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByLabel("Email")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create account" })).toHaveCount(0);
  await expectNoHorizontalScroll(page);
  await shot(page, testInfo, "025");
});
