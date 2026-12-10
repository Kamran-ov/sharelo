
import { expect, test } from "./fixtures";
import { HOME, resetFixture, shot } from "./helpers";
import { clearMail, latestLink } from "./mail";

const EMAIL = "a@example.com";
const OLD = "password1234";
const NEW = "violet-anchor-meadow-42";

test.beforeEach(() => {
  resetFixture();
  clearMail();
});

async function signIn(page: import("@playwright/test").Page, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("forgot-check-inbox", async ({ page }, testInfo) => {
  await page.goto("/login");
  await page.getByRole("link", { name: "Forgot password?" }).click();
  await expect(page).toHaveURL(/\/forgot$/);
  // The sign-in page also has an "Email" field: wait until /forgot has replaced it (CI race).
  await expect(page.getByRole("heading", { name: "Forgot password?" })).toBeVisible();
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByRole("button", { name: "Send link" }).click();
  await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
  await expect(page.getByText(EMAIL)).toBeVisible();
  await shot(page, testInfo, "028");

  const link = await latestLink(EMAIL, "/reset/");
  await page.goto(link);
  await page.getByLabel("New password", { exact: true }).fill(NEW);
  await page.getByLabel("New password again").fill(NEW);
  await shot(page, testInfo, "028", "-reset-new-password");
  await page.getByRole("button", { name: "Save and sign in" }).click();
  await expect(page).toHaveURL(/\/groups$/);
  await expect(page.getByText("Home", { exact: true })).toBeVisible();
  await shot(page, testInfo, "028", "-reset-signed-in");
  // 044 class 24: the confirm signed us in and rotated the CSRF token. The first POST after it,
  // through the app with no reload, must carry the new token (api.ts reads it per request).
  const create = page.waitForResponse((r) => r.url().endsWith("/api/groups/") && r.request().method() === "POST");
  await page.getByRole("button", { name: "New group" }).click();
  await page.getByLabel("Name").fill("After reset");
  await page.getByRole("button", { name: "Create group" }).click();
  expect((await create).status()).toBe(201);
  await expect(page.getByRole("link", { name: /After reset/ })).toBeVisible();

  await page.context().clearCookies();
  await signIn(page, OLD);
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
  await signIn(page, NEW);
  await expect(page).toHaveURL(/\/groups$/);
});

test("reset-link-used", async ({ page }, testInfo) => {
  await page.goto("/forgot");
  await expect(page.getByRole("heading", { name: "Forgot password?" })).toBeVisible();
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByRole("button", { name: "Send link" }).click();
  await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
  const link = await latestLink(EMAIL, "/reset/");
  await page.goto(link);
  await page.getByLabel("New password", { exact: true }).fill(NEW);
  await page.getByLabel("New password again").fill(NEW);
  await page.getByRole("button", { name: "Save and sign in" }).click();
  await expect(page).toHaveURL(/\/groups$/);

  await page.context().clearCookies();
  await page.goto(link);
  await page.getByLabel("New password", { exact: true }).fill("another-long-pass-77");
  await page.getByLabel("New password again").fill("another-long-pass-77");
  await page.getByRole("button", { name: "Save and sign in" }).click();
  await expect(page.getByText("This link has expired or was already used.")).toBeVisible();
  await shot(page, testInfo, "028");
});

test("settings-verify-banner", async ({ page }, testInfo) => {
  await signIn(page, OLD);
  await expect(page).toHaveURL(/\/groups$/);
  await page.goto(`/g/${HOME}/settings`);
  const banner = page.getByText("Verify your email address.");
  await expect(banner).toBeVisible();
  await shot(page, testInfo, "028");
  await page.getByRole("button", { name: "Send link" }).click();
  await expect(page.getByText("Sent. Check your inbox.")).toBeVisible();

  const link = await latestLink(EMAIL, "/verify/");
  await page.goto(link);
  await expect(page.getByRole("heading", { name: "Email verified" })).toBeVisible();
  await shot(page, testInfo, "028", "-verify-done");
  await page.goto(`/g/${HOME}/settings`);
  await expect(page.getByRole("heading", { name: "Share link" })).toBeVisible();
  await expect(banner).toHaveCount(0);
});
