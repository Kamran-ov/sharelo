// Ticket 075: creating an account through the mail, shared by the phone and desktop specs.
import type { Browser, Locator, Page, TestInfo } from "@playwright/test";

import { expect } from "./fixtures";
import { apiCall, categoryId, loginAsFixtureUser, resetFixture, shot, today } from "./helpers";
import { clearMail, latestLink } from "./mail";

export const NINA = "nina@example.com";
export const PASSWORD = "violet-anchor-meadow-42";

/** Fills the open "Create account" form and waits for the inbox page. */
export async function askForSignUpMail(form: Page | Locator, name: string, email: string) {
  await form.getByLabel("Your name").fill(name);
  await form.getByLabel("Email").fill(email);
  await expect(form.getByLabel("Password")).toHaveCount(0);
  await form.getByRole("button", { name: "Continue" }).click();
  await expect(form.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
}

/** Opens the newest sign-up link in `page` and chooses the password. */
export async function finishSignUp(page: Page, email: string, password: string) {
  await page.goto(await latestLink(email, "/sign-up/"));
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).not.toHaveURL(/\/sign-up\//);
}

/** Alice's "Flat" with the unclaimed names Janet and Cami, and a 30.00 expense for all three. */
export async function flatWithNames(page: Page) {
  resetFixture();
  clearMail();
  await loginAsFixtureUser(page);
  const { id, share_token } = (await apiCall(page, "POST", "/groups/", { name: "Flat", currency: "EUR", as_main: false })) as { id: number; share_token: string };
  await apiCall(page, "POST", `/groups/${id}/members/`, { display_name: "Janet" });
  await apiCall(page, "POST", `/groups/${id}/members/`, { display_name: "Cami" });
  const { members } = (await apiCall(page, "GET", `/groups/${id}/`)) as { members: { id: number; display_name: string }[] };
  const ids = Object.fromEntries(members.map((m) => [m.display_name, m.id])) as Record<string, number>;
  await apiCall(page, "POST", `/groups/${id}/expenses/`, {
    description: "Groceries",
    amount_cents: 3000,
    date: today(),
    category: await categoryId(page, "General"),
    payer_member: ids.Alice,
    preset: "equal",
  });
  return { id, token: share_token, ids };
}

/** KEY 2: invited, the mail is opened in another browser, and the person still reaches the group. */
export async function invitedPersonReachesTheGroup(page: Page, browser: Browser, testInfo: TestInfo) {
  const flat = await flatWithNames(page);
  const invited = await (await browser.newContext()).newPage();
  await invited.goto(`/join/${flat.token}`);
  await expect(invited.getByRole("heading", { name: "Join Flat" })).toBeVisible();
  await invited.goto("/login");
  await invited.getByRole("button", { name: "Create account" }).click();
  await askForSignUpMail(invited, "Janet", NINA);

  const elsewhere = await (await browser.newContext()).newPage();
  await finishSignUp(elsewhere, NINA, PASSWORD);
  await expect(elsewhere).toHaveURL(new RegExp(`/join/${flat.token}$`));
  await expect(elsewhere.getByRole("heading", { name: "Are you one of these?" })).toBeVisible();
  await shot(elsewhere, testInfo, "075", "-join");
  await elsewhere.getByRole("button", { name: "Janet", exact: true }).click();
  await expect(elsewhere).toHaveURL(new RegExp(`/g/${flat.id}/expenses$`));
  await expect(elsewhere.getByText("Groceries").first()).toBeVisible();
  const { my_member_id } = (await apiCall(elsewhere, "GET", `/groups/${flat.id}/`)) as { my_member_id: number };
  expect(my_member_id).toBe(flat.ids.Janet);
  await shot(elsewhere, testInfo, "075", "-group");
}

/** Every page of the new way, light and dark. */
export async function signUpScreens(page: Page, testInfo: TestInfo, checkWidth?: (page: Page) => Promise<void>) {
  resetFixture();
  clearMail();
  const both = async (name: string) => {
    for (const mode of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: mode });
      await shot(page, testInfo, "075", `-${name}-${mode}`);
    }
    await checkWidth?.(page);
  };
  await page.goto("/login");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("button", { name: "Continue" })).toBeVisible();
  await both("form");
  await askForSignUpMail(page, "Nina", NINA);
  await both("inbox");
  await page.goto(await latestLink(NINA, "/sign-up/"));
  await expect(page.getByRole("heading", { name: "Choose a password" })).toBeVisible();
  await both("password");
  await page.goto("/sign-up/not-a-link");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Link not valid" })).toBeVisible();
  await both("invalid");
}
