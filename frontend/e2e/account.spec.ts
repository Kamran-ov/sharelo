import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, expectNoHorizontalScroll, generalCategoryId, HOME, loginAsFixtureUser, resetFixture, shot, today } from "./helpers";
import { clearMail, latestLink, latestMailWith } from "./mail";

// Ticket 043: the signed-in person's own account.
const EMAIL = "a@example.com";
const PASSWORD = "password1234";
const NEW_EMAIL = "alice.new@example.com";
const NEW_PASSWORD = "violet-anchor-meadow-42";

test.beforeEach(() => {
  resetFixture();
  clearMail();
});

async function signIn(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

async function openAccount(page: Page) {
  await loginAsFixtureUser(page);
  await page.getByTestId("groups-menu").click(); // 058: Account sits in the groups header menu
  await page.getByTestId("account-link").click();
  await expect(page.getByRole("heading", { name: "Account", exact: true })).toBeVisible();
}

test("change-email", async ({ page }, testInfo) => {
  await openAccount(page);
  await expectNoHorizontalScroll(page);
  await shot(page, testInfo, "043", "-01-account");
  await page.getByTestId("change-email").click();
  await page.getByLabel("New email").fill(NEW_EMAIL);
  await page.getByLabel("Current password").fill(PASSWORD);
  await page.getByRole("button", { name: "Send confirmation link" }).click();
  await expect(page.getByTestId("email-sent")).toContainText(NEW_EMAIL);
  await shot(page, testInfo, "043", "-02-link-sent");

  const link = await latestLink(NEW_EMAIL, "/confirm-email/");
  await page.goto(link);
  await expect(page.getByTestId("new-email")).toContainText(NEW_EMAIL);
  await shot(page, testInfo, "043", "-03-confirmed");
  await latestMailWith(EMAIL, "was changed to alice.new@example.com");

  // The same link again is refused.
  await page.goto(link);
  await expect(page.getByRole("alert")).toHaveText("This link has expired or was already used.");
  await shot(page, testInfo, "043", "-04-link-used");

  await page.context().clearCookies();
  await signIn(page, EMAIL, PASSWORD);
  await expect(page.getByRole("alert")).toBeVisible();
  await signIn(page, NEW_EMAIL, PASSWORD);
  await expect(page).toHaveURL(/\/groups$/);
});

test("change-password", async ({ page, browser, baseURL }, testInfo) => {
  const other = await browser.newContext({ baseURL });
  const otherPage = await other.newPage();
  await signIn(otherPage, EMAIL, PASSWORD);
  await expect(otherPage).toHaveURL(/\/groups$/);

  await openAccount(page);
  await page.getByTestId("change-password").click();
  const sheet = page.getByRole("dialog");
  await sheet.getByLabel("Current password").fill(PASSWORD);
  await sheet.getByLabel("New password", { exact: true }).fill(NEW_PASSWORD);
  await sheet.getByLabel("New password again").fill("violet-anchor-meadow-43");
  await expect(sheet.getByText("The new passwords don't match.")).toBeVisible();
  await shot(page, testInfo, "043", "-01-mismatch");
  await sheet.getByLabel("New password again").fill(NEW_PASSWORD);
  await sheet.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByTestId("password-changed")).toBeVisible();
  await shot(page, testInfo, "043", "-02-changed");

  // This tab is still signed in; the other device is not.
  await page.goto("/groups");
  await expect(page).toHaveURL(/\/groups$/);
  await otherPage.goto("/groups");
  await expect(otherPage).toHaveURL(/\/login$/);
  await other.close();
});

test("delete-account", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  const home = (await apiCall(page, "GET", `/groups/${HOME}/`)) as { share_token: string };
  const solo = (await apiCall(page, "POST", "/groups/", { name: "My diary", currency: "EUR" })) as { id: number };
  await apiCall(page, "POST", `/groups/${solo.id}/expenses/`, {
    description: "Coffee",
    amount_cents: 250,
    date: today(),
    category: await generalCategoryId(page),
  });
  const before = await page.request.get(`/api/groups/${HOME}/balances/`);
  expect(before.ok()).toBe(true);
  const balancesBefore = ((await before.json()) as { nets: unknown }).nets;

  await page.getByTestId("groups-menu").click(); // 058: Account sits in the groups header menu
  await page.getByTestId("account-link").click();
  await page.getByTestId("delete-account").click();
  const summary = page.getByTestId("delete-summary");
  await expect(summary).toContainText("My diary (just you): deleted with its 1 expense");
  await expect(summary).toContainText("You stay in 1 shared group as a former member");
  await page.getByLabel("Password").fill(PASSWORD);
  await expect(page.getByTestId("delete-confirm")).toBeDisabled();
  await page.getByLabel('Type "delete" to confirm').fill("delete");
  await shot(page, testInfo, "043", "-01-confirm");
  await page.getByTestId("delete-confirm").click();
  await expect(page.getByTestId("login-notice")).toHaveText("Your account was deleted.");
  await shot(page, testInfo, "043", "-02-deleted");

  // Old credentials fail; the former member is not offered on Home's join page.
  await signIn(page, EMAIL, PASSWORD);
  await expect(page.getByRole("alert")).toBeVisible();
  const join = (await (await page.request.get(`/api/join/${home.share_token}/`)).json()) as {
    unclaimed_members: { display_name: string }[];
  };
  expect(join.unclaimed_members.map((m) => m.display_name)).not.toContain("Alice");

  // Bea's view of Home: the same balances as before the delete.
  await signIn(page, "b@example.com", PASSWORD);
  await expect(page).toHaveURL(/\/groups$/);
  const after = (await apiCall(page, "GET", `/groups/${HOME}/balances/`)) as { nets: unknown };
  expect(after.nets).toEqual(balancesBefore);
});
